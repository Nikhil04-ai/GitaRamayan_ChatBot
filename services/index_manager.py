"""Build and activate complete, immutable FAISS/SQLite releases."""

import hashlib
import json
import logging
import os
import sqlite3
import struct
import subprocess
import time
import uuid
from contextlib import closing
from pathlib import Path

import faiss
from filelock import FileLock

from config import Config
from services.api_client import APIClient

ARTIFACTS = ("vector_index.faiss", "metadata.db", "manifest.json")
logger = logging.getLogger(__name__)


def checksum(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def active_release(root=None):
    root = Path(root or Config.INDEX_DIR)
    pointer = root / "active.json"
    if not pointer.exists():
        return None, {}
    for attempt in range(8):
        try:
            content = json.loads(pointer.read_text(encoding="utf-8"))
            break
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.001 * (2 ** attempt))
    if not isinstance(content, dict):
        raise ValueError("Invalid active release pointer")
    build_id = content["build_id"]
    if not isinstance(build_id, str) or not build_id or Path(build_id).name != build_id or build_id in (".", "..") or "/" in build_id or "\\" in build_id:
        raise ValueError("Invalid active build identifier")
    return root / build_id, content


def active_directory(root=None):
    return active_release(root)[0]


def validate_release(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("checksums"), dict):
        raise ValueError("Invalid index manifest")
    if (manifest.get("schema_version") != 1
            or manifest.get("embedding_model") != Config.EMBEDDING_MODEL
            or manifest.get("embedding_provider", "mistral") != Config.EMBEDDING_PROVIDER):
        raise ValueError("Incompatible index manifest")
    if manifest.get("embedding_dimension") != Config.EMBEDDING_DIMENSION or manifest.get("normalization") != "l2":
        raise ValueError("Incompatible embedding configuration")
    if Config.EMBEDDING_PROVIDER == "local" and (
            manifest.get("embedding_revision") != Config.LOCAL_MODEL_REVISION
            or manifest.get("embedding_variant") != Config.LOCAL_MODEL_FILE):
        raise ValueError("Incompatible local embedding model")
    for filename in ARTIFACTS[:2]:
        if checksum(directory / filename) != manifest["checksums"][filename]:
            raise ValueError("Artifact checksum mismatch")
    index = faiss.read_index(str(directory / "vector_index.faiss"))
    if index.d != Config.EMBEDDING_DIMENSION or index.ntotal <= 0 or not index.is_trained or index.metric_type != faiss.METRIC_INNER_PRODUCT:
        raise ValueError("Invalid vector index")
    with closing(sqlite3.connect((directory / "metadata.db").resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Metadata integrity check failed")
        ids = [row[0] for row in connection.execute("SELECT id FROM docs ORDER BY id")]
        counts = dict(connection.execute("SELECT source, COUNT(*) FROM docs GROUP BY source"))
        for text, source, metadata in connection.execute("SELECT text, source, meta FROM docs"):
            if not isinstance(text, str) or not text.strip() or not isinstance(source, str) or not source:
                raise ValueError("Invalid passage metadata")
            if not isinstance(json.loads(metadata or "{}"), dict):
                raise ValueError("Invalid nested passage metadata")
    if ids != list(range(index.ntotal)) or manifest.get("document_count") != index.ntotal:
        raise ValueError("Vector and metadata IDs differ")
    if counts != manifest.get("source_counts"):
        raise ValueError("Source counts differ")
    if not set(manifest.get("required_sources", [])) <= set(counts):
        raise ValueError("Required source is missing")
    return manifest


def _activate(directory, root):
    manifest = validate_release(directory)
    previous = active_directory(root)
    if previous == Path(directory):
        return manifest
    pointer = {
        "build_id": Path(directory).name,
        "previous_build_id": previous.name if previous else None,
        "manifest_sha256": checksum(Path(directory) / "manifest.json"),
    }
    temporary = root / f".active-{uuid.uuid4().hex}.json"
    try:
        temporary.write_text(json.dumps(pointer, indent=2) + "\n", encoding="utf-8")
        for attempt in range(8):
            try:
                os.replace(temporary, root / "active.json")
                break
            except PermissionError:
                # Windows readers can briefly hold a handle without delete sharing.
                if attempt == 7:
                    raise
                time.sleep(0.01 * (2 ** attempt))
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


def activate_release(directory, root=None):
    root = Path(root or Config.INDEX_DIR)
    directory = Path(directory).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if directory.parent != root.resolve():
        raise ValueError("Release must be a direct child of the index directory")
    with FileLock(str(root / ".release.lock"), timeout=0):
        return _activate(directory, root)


def rollback(root=None):
    root = Path(root or Config.INDEX_DIR)
    with FileLock(str(root / ".release.lock"), timeout=0):
        pointer = json.loads((root / "active.json").read_text(encoding="utf-8"))
        build_id = pointer.get("previous_build_id")
        if not build_id or build_id in (".", "..") or Path(build_id).name != build_id or "/" in build_id or "\\" in build_id:
            raise ValueError("No valid previous release")
        return _activate(root / build_id, root)


def write_manifest(directory, source_manifest, required_sources):
    directory = Path(directory)
    with closing(sqlite3.connect(directory / "metadata.db")) as connection:
        counts = dict(connection.execute("SELECT source, COUNT(*) FROM docs GROUP BY source"))
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=Config.BASE_DIR,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        revision = "unknown"
    manifest = {
        "schema_version": 1, "build_id": directory.name,
        "embedding_provider": Config.EMBEDDING_PROVIDER,
        "embedding_model": Config.EMBEDDING_MODEL, "embedding_dimension": Config.EMBEDDING_DIMENSION,
        "normalization": "l2", "document_count": sum(counts.values()),
        "source_counts": counts, "required_sources": list(required_sources),
        "code_revision": revision, "corpus": source_manifest,
        "checksums": {name: checksum(directory / name) for name in ARTIFACTS[:2]},
    }
    if Config.EMBEDDING_PROVIDER == "local":
        manifest["embedding_revision"] = Config.LOCAL_MODEL_REVISION
        manifest["embedding_variant"] = Config.LOCAL_MODEL_FILE
    (directory / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def cached_build_embeddings(api, texts, cache_path):
    """Keep completed maintenance batches reusable across interrupted builds."""
    signature = json.dumps([Config.EMBEDDING_PROVIDER, Config.EMBEDDING_MODEL, Config.EMBEDDING_DIMENSION,
                            Config.LOCAL_MODEL_REVISION if Config.EMBEDDING_PROVIDER == "local" else None,
                            Config.LOCAL_MODEL_FILE if Config.EMBEDDING_PROVIDER == "local" else None,
                            "RETRIEVAL_DOCUMENT"], separators=(",", ":"))
    vectors = []
    with closing(sqlite3.connect(cache_path)) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS embeddings (key TEXT PRIMARY KEY, vector BLOB NOT NULL)")
        for start in range(0, len(texts), 32):
            batch = texts[start:start + 32]
            keys = [hashlib.sha256((signature + "\n" + text).encode("utf-8")).hexdigest() for text in batch]
            cached = [connection.execute("SELECT vector FROM embeddings WHERE key=?", (key,)).fetchone()
                      for key in keys]
            missing = [index for index, row in enumerate(cached) if row is None]
            generated = api.get_embeddings([batch[index] for index in missing]) if missing else []
            APIClient.validate_embeddings(generated, len(missing), Config.EMBEDDING_DIMENSION)
            records = [(keys[index], struct.pack(f"<{Config.EMBEDDING_DIMENSION}d", *vector))
                       for index, vector in zip(missing, generated)]
            with connection:
                connection.executemany("INSERT OR REPLACE INTO embeddings VALUES (?, ?)", records)
            by_index = dict(zip(missing, generated))
            vectors.extend(list(struct.unpack(f"<{Config.EMBEDDING_DIMENSION}d", row[0])) if row is not None else by_index[index]
                           for index, row in enumerate(cached))
    return APIClient.validate_embeddings(vectors, len(texts), Config.EMBEDDING_DIMENSION)


def build_index(force_reload=False, root=None, api_client=None, processor=None):
    from services.document_processor import DocumentProcessor
    from services.faiss_vector_store import FaissVectorStore

    root = Path(root or Config.INDEX_DIR)
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(str(root / ".release.lock"), timeout=0):
        current = active_directory(root)
        if current and not force_reload:
            return validate_release(current)
        api = api_client or APIClient()
        cache_path = root / ".embedding-cache.db"

        def embed(texts):
            if api_client is not None:
                return api.get_embeddings(texts)
            return cached_build_embeddings(api, texts, cache_path)

        if hasattr(api, "capabilities") and not api.capabilities()["embeddings_configured"]:
            from services.errors import EmbeddingUnavailable
            raise EmbeddingUnavailable()
        processor = processor or DocumentProcessor()
        documents = processor.process_all_files()
        if not documents:
            raise ValueError("No documents were produced")
        logger.info("Preparing %s document chunks with %s", len(documents), Config.EMBEDDING_MODEL)
        sample_count = min(2048, len(documents))
        sample_ids = [0] if sample_count == 1 else [i * (len(documents) - 1) // (sample_count - 1) for i in range(sample_count)]
        sample_vectors = embed([documents[index]["text"] for index in sample_ids])
        logger.info("Embedded %s representative chunks for index training", sample_count)
        APIClient.validate_embeddings(sample_vectors, len(sample_ids), Config.EMBEDDING_DIMENSION)
        cached_vectors = dict(zip(sample_ids, sample_vectors))
        build_id = "build-" + uuid.uuid4().hex
        directory = root / build_id
        directory.mkdir()
        store = FaissVectorStore(index_file=directory / "vector_index.faiss",
                                 db_file=directory / "metadata.db", read_only=False)
        try:
            store.train(sample_vectors)
            for start in range(0, len(documents), 64):
                batch = documents[start:start + 64]
                missing_ids = [index for index in range(start, start + len(batch)) if index not in cached_vectors]
                missing_vectors = embed([documents[index]["text"] for index in missing_ids])
                APIClient.validate_embeddings(missing_vectors, len(missing_ids), Config.EMBEDDING_DIMENSION)
                batch_vectors = dict(zip(missing_ids, missing_vectors))
                embeddings = [cached_vectors.get(index, batch_vectors.get(index)) for index in range(start, start + len(batch))]
                APIClient.validate_embeddings(embeddings, len(batch), Config.EMBEDDING_DIMENSION)
                store.add_documents([{**doc, "embedding": vector} for doc, vector in zip(batch, embeddings)])
                completed = start + len(batch)
                if completed % 1024 == 0 or completed == len(documents):
                    logger.info("Indexed %s of %s document chunks", completed, len(documents))
            store.save()
        finally:
            store.close()
        corpus = getattr(processor, "source_manifest", [])
        required = getattr(processor, "required_sources", list(Config.get_data_files()))
        write_manifest(directory, corpus, required)
        return _activate(directory, root)


def adopt_legacy(index_file, db_file, embedding_model, root=None):
    """Explicitly attest the embedding model of an existing index before import."""
    import shutil

    if embedding_model != Config.EMBEDDING_MODEL:
        raise ValueError("Legacy model must match the configured embedding model")
    root = Path(root or Config.INDEX_DIR)
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(str(root / ".release.lock"), timeout=0):
        directory = root / ("legacy-" + uuid.uuid4().hex)
        directory.mkdir()
        shutil.copyfile(index_file, directory / "vector_index.faiss")
        with closing(sqlite3.connect(Path(db_file).resolve().as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(directory / "metadata.db")) as target:
                source.backup(target)
        write_manifest(directory, [{"legacy": True, "embedding_model_attested": embedding_model}], [])
        return _activate(directory, root)
