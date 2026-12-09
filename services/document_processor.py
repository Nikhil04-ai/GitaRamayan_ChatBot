"""Validate source records, preserve variants, and build canonical passage chunks."""

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from config import Config
from services.ramayana_review import exclusion_reason, reviewed_reference
from services.sources import SOURCE_CATALOG, passage_metadata, numeric_reference, verse_reference
from utils.text_utils import TextChunker


class DocumentProcessor:
    def __init__(self):
        self.config = Config()
        self.chunker = TextChunker(self.config.CHUNK_SIZE, self.config.CHUNK_OVERLAP)
        self.source_manifest = []
        self.required_sources = []
        self.excluded_records = {}

    @staticmethod
    def _verse_record(row, source):
        if "Book Name" in row:
            chapter, verse, book, translation = row["Chapter"], row["Verse"], row["Book Name"], row["Content"]
        elif "book_name" in row:
            chapter, book, translation = row["chapter_number"], row["book_name"], row["verse"]
            numbers = row["verse_number"]
            if isinstance(numbers, list):
                verse = ", ".join(str(number) for number in numbers)
            else:
                verse = numbers
        elif "Kanda" in row:
            chapter, verse, book, translation = row["Sarga"], row["Shloka"], row["Kanda"], row["Original_Text"]
        else:
            chapter, verse, book, translation = row["chapter"], row["verse"], "", row.get("translation", "")
        if not isinstance(translation, str) or not translation.strip():
            raise ValueError("Verse translation is empty")
        metadata = passage_metadata(source, chapter, verse, book)
        if metadata["scripture"] == "ramayana":
            corrected = reviewed_reference(metadata, translation.strip())
            if corrected:
                book, chapter, verse = corrected
                original_id = metadata["passage_id"]
                metadata = passage_metadata(source, chapter, verse, book)
                metadata["original_passage_id"] = original_id
        metadata["question"] = str(row.get("question", "") or "")
        metadata["original_record"] = row
        return {
            "source": source, "chapter": verse_reference(re.sub(r"^Sarga\s*", "", str(chapter), flags=re.IGNORECASE))[0],
            "verse": verse_reference(verse)[0], "sanskrit": str(row.get("sanskrit", "") or ""),
            "translation": translation.strip(), "explanation": str(row.get("explanation", "") or ""),
            "metadata": metadata,
        }

    @staticmethod
    def _character_records(data, source):
        records = []
        for name, info in data["allowed_entities"].items():
            if not isinstance(info, dict):
                raise ValueError("Invalid character record")
            metadata = passage_metadata(source, character=name)
            metadata.update(character_name=name, aliases=info.get("aliases", []), original_record=info)
            records.append({
                "source": source, "chapter": "", "verse": "", "sanskrit": "",
                "translation": str(info.get("description", "")), "explanation": str(info.get("notes", "")),
                "metadata": metadata,
            })
        return records

    def _read_csv_records(self, filepath, source):
        with Path(filepath).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            records = []
            for row in reader:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"CSV field count mismatch in {Path(filepath).name}, row {reader.line_num}")
                records.append(self._verse_record(row, source))
            return records

    def _read_json_records(self, filepath, source):
        data = json.loads(Path(filepath).read_text(encoding="utf-8"))
        if isinstance(data, list):
            records = []
            excluded = []
            for index, row in enumerate(data):
                content = row.get("Content", row.get("Original_Text", row.get("verse")))
                reason = "empty_translation" if isinstance(content, str) and not content.strip() else exclusion_reason(row)
                if reason:
                    excluded.append({"row_index": index, "reason": reason, "record": row})
                    continue
                records.append(self._verse_record(row, source))
            self.excluded_records[source] = excluded
            return records
        if isinstance(data, dict) and "allowed_entities" in data:
            return self._character_records(data, source)
        if isinstance(data, dict) and isinstance(data.get("text"), str):
            return self._structured_text_records(data["text"], source)
        raise ValueError("Unsupported source format")

    def _structured_text_records(self, text, source):
        book = text.splitlines()[0].strip()
        records = []
        pattern = r"Chapter:\s*(\d+)\s*\nVerse:\s*(\d+)\s*\nContent:\s*([\s\S]*?)(?=\n-{10,}|\Z)"
        for match in re.finditer(pattern, text.replace("\r\n", "\n")):
            records.append(self._verse_record({
                "Book Name": book, "Chapter": match[1], "Verse": match[2], "Content": match[3].strip()
            }, source))
        if not records:
            raise ValueError("Text contains no supported verse records")
        return records

    @staticmethod
    def _record_text(record):
        meta = record["metadata"]
        parts = [meta["reference"]]
        if meta.get("character_name"):
            parts.append("Also known as " + ", ".join(meta.get("aliases", [])))
        for key in ("sanskrit", "translation", "explanation"):
            if record.get(key):
                parts.append(record[key])
        if meta.get("question"):
            parts.append(meta["question"])
        return "\n\n".join(parts)

    def _chunks(self, records):
        documents = []
        for record in records:
            text = self._record_text(record)
            # Keep the original verse or character profile together when concise.
            if len(text) <= self.config.CHUNK_SIZE:
                chunks = [text]
            else:
                chunks = self.chunker.chunk_text(text)
            fingerprint = hashlib.sha256(
                (record["metadata"]["passage_id"] + "|" + record["metadata"]["edition"] + "|" + text).encode("utf-8")
            ).hexdigest()[:20]
            for index, chunk in enumerate(chunks):
                metadata = {**record["metadata"], "chunk_index": index, "total_chunks": len(chunks),
                            "document_id": f"{fingerprint}:{index}", "verse_id": record["metadata"]["passage_id"]}
                documents.append({**record, "text": chunk, "metadata": metadata})
        return documents

    def process_csv_file(self, filepath, source_name):
        return self._chunks(self._read_csv_records(filepath, source_name))

    def process_json_file(self, filepath, source_name):
        return self._chunks(self._read_json_records(filepath, source_name))

    def process_txt_file(self, filepath, source_name):
        return self._chunks(self._structured_text_records(Path(filepath).read_text(encoding="utf-8"), source_name))

    def process_all_files(self):
        records = []
        self.source_manifest = []
        for source, filename in self.config.get_data_files().items():
            filepath = Path(self.config.DATA_DIR) / filename
            raw = filepath.read_bytes()
            loader = self._read_csv_records if filepath.suffix == ".csv" else self._read_json_records
            loaded = loader(filepath, source)
            if not loaded:
                raise ValueError(f"Required source has no records: {source}")
            references = Counter(record["metadata"]["passage_id"] for record in loaded)
            self.source_manifest.append({
                "source": source, **SOURCE_CATALOG[source], "sha256": hashlib.sha256(raw).hexdigest(),
                "record_count": len(loaded), "unique_passages": len(references),
                "repeated_reference_rows": len(loaded) - len(references),
                "excluded_records": self.excluded_records.get(source, []),
                "references_requiring_review": sorted({record["metadata"]["passage_id"] for record in loaded
                                                       if record["metadata"].get("reference_status") == "requires_review"}),
                "provenance_status": "Translator, edition attribution, and reuse terms require review",
            })
            records.extend(loaded)
        # Merge Gita QA fields into matching commentary records, preserving source records.
        commentary = {record["metadata"]["passage_id"]: record for record in records if record["source"] == "processed_gita"}
        merged = []
        for record in records:
            target = commentary.get(record["metadata"]["passage_id"])
            if record["source"] == "bhagavad_gita_qa" and target and record["translation"] == target["translation"]:
                target["metadata"]["source_keys"] = ["bhagavad_gita_qa", "processed_gita"]
                target["metadata"]["question"] = record["metadata"]["question"]
                target["metadata"]["qa_original_record"] = record["metadata"]["original_record"]
                continue
            merged.append(record)
        # Collapse exact repeated records within an edition, preserving all raw rows in the source files.
        unique = {}
        for record in merged:
            key = (record["metadata"]["passage_id"], record["metadata"]["edition"], self._record_text(record))
            unique.setdefault(key, record)
        documents = self._chunks(unique.values())
        self.required_sources = sorted({record["source"] for record in unique.values()})
        return documents
