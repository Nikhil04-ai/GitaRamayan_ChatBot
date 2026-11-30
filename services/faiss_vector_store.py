import json
import logging
import math
import sqlite3
import threading
from pathlib import Path

import faiss
import numpy as np

from config import Config
from services.errors import IndexUnavailable

logger = logging.getLogger(__name__)
_COLUMNS = ["text", "source", "chapter", "verse", "sanskrit", "translation", "explanation"]


class FaissVectorStore:
    def __init__(self, embedding_dim=None, index_file=None, db_file=None, read_only=True):
        embedding_dim = embedding_dim or Config.EMBEDDING_DIMENSION
        self.embedding_dim = embedding_dim
        self.read_only = read_only
        self._lock = threading.RLock()
        self._conn = None
        self.index = None
        self._directory = None
        self._manifest_hash = None
        self._explicit = index_file is not None
        self.index_file = Path(index_file or Config.BASE_DIR / "vector_index.faiss")
        self.db_file = Path(db_file or Config.BASE_DIR / "metadata.db")
        self.status = "unavailable"
        if not read_only:
            self.index = faiss.IndexScalarQuantizer(
                embedding_dim, faiss.ScalarQuantizer.QT_8bit, faiss.METRIC_INNER_PRODUCT
            )
            self._conn = sqlite3.connect(str(self.db_file), check_same_thread=False)
            cols = ", ".join(f"{column} TEXT" for column in _COLUMNS)
            self._conn.execute(f"CREATE TABLE docs (id INTEGER PRIMARY KEY, {cols}, meta TEXT)")
            self._conn.execute("CREATE INDEX idx_chapter_verse ON docs(chapter, verse)")
            self._conn.execute("CREATE INDEX idx_source ON docs(source)")
            self._conn.commit()
            self.status = "available"

    def _refresh(self):
        if not self.read_only:
            return
        from services.index_manager import active_release, checksum, validate_release

        try:
            if self._explicit:
                directory, pointer = self.index_file.parent, {}
            else:
                directory, pointer = active_release()
            if directory is None:
                raise ValueError("No active index")
            pointer_hash = pointer.get("manifest_sha256")
            if directory == self._directory and pointer_hash == self._manifest_hash:
                return
            manifest = validate_release(directory)
            if pointer_hash and checksum(directory / "manifest.json") != pointer_hash:
                raise ValueError("Manifest checksum mismatch")
            index = faiss.read_index(str(directory / "vector_index.faiss"))
            connection = sqlite3.connect((directory / "metadata.db").resolve().as_uri() + "?mode=ro",
                                         uri=True, check_same_thread=False)
            self.close()
            self._conn = connection
            self.index = index
            self._directory = directory
            self._manifest_hash = pointer_hash
            self.manifest = manifest
            self.status = "available"
        except (OSError, ValueError, KeyError, sqlite3.Error, RuntimeError) as error:
            if self._directory is not None:
                logger.warning("Index release refresh failed (%s)", error)
            self.status = "unavailable"

    def close(self):
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
            self._directory = None
            self.status = "unavailable"

    def train(self, vectors):
        if self.read_only:
            raise RuntimeError("Serving indexes are read-only")
        array = np.asarray([np.asarray(vector, dtype=np.float64) / math.hypot(*vector) for vector in vectors], dtype=np.float32)
        self.index.train(array)

    def add_documents(self, documents):
        if self.read_only:
            raise RuntimeError("Serving indexes are read-only")
        from services.api_client import APIClient

        vectors = APIClient.validate_embeddings([doc["embedding"] for doc in documents], len(documents), self.embedding_dim)
        if not vectors:
            return
        array = np.asarray([np.asarray(vector, dtype=np.float64) / math.hypot(*vector) for vector in vectors], dtype=np.float32)
        with self._lock:
            first_id = self.index.ntotal
            if not self.index.is_trained:
                self.index.train(array)
            self.index.add(array)
            rows = []
            for offset, doc in enumerate(documents):
                rows.append((first_id + offset, *[str(doc.get(key, "") or "") for key in _COLUMNS],
                             json.dumps(doc.get("metadata", {}), ensure_ascii=False)))
            self._conn.executemany("INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
            self._conn.commit()

    def save(self):
        if self.read_only:
            raise RuntimeError("Serving indexes are read-only")
        with self._lock:
            self._conn.commit()
            faiss.write_index(self.index, str(self.index_file))

    def clear_collection(self):
        raise RuntimeError("Use a replacement build to clear an index")

    @staticmethod
    def _row_to_dict(row):
        return {**{column: row[i + 1] for i, column in enumerate(_COLUMNS)},
                "metadata": json.loads(row[len(_COLUMNS) + 1] or "{}")}

    def get_character_profiles(self, passage_ids, source_filter=None):
        sources = ("ramayana_characters", "mahabharata_characters")
        if source_filter:
            allowed = (source_filter,) if isinstance(source_filter, str) else source_filter
            sources = tuple(source for source in sources if source in allowed)
        if not sources or not passage_ids:
            return []
        with self._lock:
            self._refresh()
            if self.status != "available":
                raise IndexUnavailable()
            source_params = ",".join("?" for _ in sources)
            passage_params = ",".join("?" for _ in passage_ids)
            rows = self._conn.execute(
                f"SELECT * FROM docs WHERE source IN ({source_params}) "
                f"AND json_extract(meta, '$.passage_id') IN ({passage_params}) ORDER BY id",
                (*sources, *passage_ids),
            )
            profiles = {}
            for row in rows:
                doc = self._row_to_dict(row)
                meta = doc["metadata"]
                text = "\n\n".join(filter(None, (meta["reference"], doc["translation"], doc["explanation"])))
                profiles.setdefault(meta["passage_id"], {**doc, "text": text, "score": 1.0})
            return [profiles[passage_id] for passage_id in passage_ids if passage_id in profiles]

    def search(self, query_embedding, limit=10, source_filter=None):
        with self._lock:
            self._refresh()
            if self.status != "available":
                raise IndexUnavailable()
            vector = np.asarray(query_embedding, dtype=np.float64).reshape(1, -1)
            if vector.shape[1] != self.embedding_dim or not np.isfinite(vector).all() or np.linalg.norm(vector) == 0:
                raise ValueError("Invalid query vector")
            vector = np.asarray(vector / math.hypot(*query_embedding), dtype=np.float32)
            k = min(max(limit * 3, limit), self.index.ntotal)
            eligible = None
            allowed = [source_filter] if isinstance(source_filter, str) else source_filter
            if allowed:
                sql_sources = set(allowed)
                if "bhagavad_gita_qa" in sql_sources:
                    sql_sources.add("processed_gita")
                placeholders = ",".join("?" for _ in sql_sources)
                eligible = {row[0] for row in self._conn.execute(
                    f"SELECT id FROM docs WHERE source IN ({placeholders})", sorted(sql_sources)
                )}
                if not eligible:
                    return []
            while True:
                scores, ids = self.index.search(vector, k)
                candidates = [(float(score), int(value)) for score, value in zip(scores[0], ids[0])
                              if value >= 0 and (eligible is None or int(value) in eligible)]
                results = []
                for start in range(0, len(candidates), 100):
                    batch = candidates[start:start + 100]
                    placeholders = ",".join("?" for _ in batch)
                    rows = {row[0]: row for row in self._conn.execute(
                        f"SELECT * FROM docs WHERE id IN ({placeholders})", [value for _, value in batch]
                    )}
                    for score, index_id in batch:
                        row = rows.get(index_id)
                        if row is None:
                            continue
                        doc = self._row_to_dict(row)
                        source_keys = doc["metadata"].get("source_keys", [doc["source"]])
                        if allowed and not set(allowed).intersection(source_keys):
                            continue
                        results.append({**doc, "score": score})
                        if len(results) >= limit:
                            return results
                if not source_filter or k >= self.index.ntotal:
                    return results
                k = min(k * 2, self.index.ntotal)

    def get_by_verse_id(self, chapter, verse, **filters):
        from services.sources import SOURCE_CATALOG, KANDAS, passage_metadata, verse_reference
        with self._lock:
            self._refresh()
            if self.status != "available":
                raise IndexUnavailable()
            scripture = filters.get("scripture", "gita")
            kanda = filters.get("kanda", "")
            matches = {}
            for row in self._conn.execute("SELECT * FROM docs WHERE chapter=? OR chapter LIKE '%,%' ORDER BY id", (str(chapter),)):
                doc = self._row_to_dict(row)
                meta = doc["metadata"]
                if str(chapter) not in meta.get("chapter_members", [doc["chapter"]]):
                    continue
                info = SOURCE_CATALOG.get(doc["source"], {})
                allowed = filters.get("source_filter")
                if allowed and not set(allowed).intersection(meta.get("source_keys", [doc["source"]])):
                    continue
                if meta.get("scripture", info.get("scripture")) != scripture:
                    continue
                if not meta.get("passage_id") and info:
                    book = meta.get("book_name", meta.get("kanda", ""))
                    try:
                        meta.update(passage_metadata(doc["source"], doc["chapter"], doc["verse"], book))
                    except ValueError:
                        continue
                if kanda and meta.get("kanda") != kanda:
                    continue
                members = meta.get("verse_members") or verse_reference(doc["verse"])[1]
                if str(verse) not in members:
                    continue
                key = (meta.get("passage_id"), meta.get("edition"), doc["translation"])
                matches.setdefault(key, doc)
            values = list(matches.values())
            kandas = sorted({doc["metadata"].get("kanda", "") for doc in values})
            if scripture == "ramayana" and len(kandas) > 1 and not kanda:
                return {"status": "ambiguous", "kandas": [{"id": key, "label": KANDAS[key]} for key in kandas]}
            if not values:
                return None
            values.sort(key=lambda doc: (not bool(doc["explanation"]), doc["metadata"].get("edition", "")))
            primary = values[0]
            return {**primary, "reference": primary["metadata"].get("reference", ""),
                    "variants": [{"source": doc["source"], "reference": doc["metadata"].get("reference", ""),
                                  "translation": doc["translation"], "edition": doc["metadata"].get("edition", "")}
                                 for doc in values[1:]]}

    def get_collection_info(self):
        with self._lock:
            self._refresh()
            if self.status != "available":
                return {"points_count": 0, "indexed_vectors_count": 0, "status": self.status, "source_counts": {}}
            counts = dict(self._conn.execute("SELECT source, COUNT(*) FROM docs GROUP BY source"))
            return {"points_count": sum(counts.values()), "indexed_vectors_count": self.index.ntotal,
                    "status": self.status, "source_counts": counts,
                    "build_id": getattr(self, "manifest", {}).get("build_id")}
