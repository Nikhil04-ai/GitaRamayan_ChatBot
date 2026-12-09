import json
from collections import Counter

import pytest

from config import Config
from services.document_processor import DocumentProcessor
from services.faiss_vector_store import FaissVectorStore
from services.sources import passage_metadata, verse_reference
from utils.text_utils import TextChunker


@pytest.mark.parametrize("length,expected", [(0, []), (399, [399]), (400, [400]), (401, [400, 101]), (700, [400, 400])])
def test_chunk_boundaries(length, expected):
    assert list(map(len, TextChunker().chunk_text("x" * length))) == expected


@pytest.mark.parametrize("size,overlap", [(0, 0), (400, 400), (400, -1)])
def test_invalid_chunk_settings(size, overlap):
    with pytest.raises(ValueError):
        TextChunker(size, overlap)


def test_corpus_ingestion_preserves_variants_and_reports_anomalies():
    processor = DocumentProcessor()
    documents = processor.process_all_files()
    assert {d["metadata"]["scripture"] for d in documents} == {"gita", "ramayana", "mahabharata"}
    gita = [doc for doc in documents if doc["metadata"]["passage_id"] == "gita:1:1"]
    assert gita and any(doc["explanation"] for doc in gita)
    assert gita[0]["metadata"]["question"]
    assert gita[0]["metadata"]["source_keys"] == ["bhagavad_gita_qa", "processed_gita"]
    assert len({doc["metadata"]["document_id"] for doc in documents}) == len(documents)
    exclusions = Counter(row["reason"] for source in processor.source_manifest for row in source["excluded_records"])
    assert exclusions == {"empty_translation": 2, "editorial_note_outside_numbered_verses": 2}
    assert all(not source["references_requiring_review"] for source in processor.source_manifest)
    by_id = {doc["metadata"]["passage_id"] for doc in documents}
    assert "ramayana:aranya:3:27" not in by_id and "ramayana:aranya:1:2000" not in by_id
    corrected = [doc for doc in documents if doc["metadata"].get("original_passage_id") ==
                 "ramayana:bala:51:22,23,24,2125,26,27,28a"]
    assert {doc["metadata"]["edition"] for doc in corrected} == {"ramayana-verses", "ramayana-iyd"}
    assert all("25" in doc["metadata"]["verse_members"] and "2125" not in doc["metadata"]["verse_members"]
               for doc in corrected)
    assert len({doc["metadata"]["edition"] for doc in documents if doc["source"].startswith("ramayana_")}) == 3


def write_passage(store, source, chapter, verse, book="", explanation=""):
    vector = [0.0] * Config.EMBEDDING_DIMENSION
    vector[0] = 1
    store.add_documents([{
        "source": source, "chapter": chapter, "verse": verse, "translation": book or "Gita",
        "explanation": explanation, "text": f"{source} {book}", "embedding": vector,
        "metadata": passage_metadata(source, chapter, verse, book),
    }])


def test_exact_lookup_distinguishes_scriptures_and_kandas(tmp_path):
    store = FaissVectorStore(index_file=tmp_path / "vector_index.faiss", db_file=tmp_path / "metadata.db", read_only=False)
    write_passage(store, "processed_gita", "1", "1", explanation="Commentary")
    write_passage(store, "ramayana_iyd_dataset", "1", "1", "Bala Kanda")
    write_passage(store, "ramayana_iyd_dataset", "1", "1", "Ayodhya Kanda")
    assert store.get_by_verse_id("1", "1")["explanation"] == "Commentary"
    assert store.get_by_verse_id("1", "1", scripture="ramayana")["status"] == "ambiguous"
    assert store.get_by_verse_id("1", "1", scripture="ramayana", kanda="ayodhya")["reference"] == "Ayodhya Kanda 1.1"
    store.close()


def test_selected_source_beyond_global_top_sixty(tmp_path):
    store = FaissVectorStore(index_file=tmp_path / "vector_index.faiss", db_file=tmp_path / "metadata.db", read_only=False)
    rows = []
    for i in range(75):
        vector = [0.0] * Config.EMBEDDING_DIMENSION
        vector[0] = 1
        rows.append({"source": "processed_gita", "text": str(i), "embedding": vector})
    target = [0.0] * Config.EMBEDDING_DIMENSION
    target[0], target[1] = 0.8, 0.2
    rows.append({"source": "ramayana_iyd_dataset", "text": "target", "embedding": target})
    store.add_documents(rows)
    query = [1.0] + [0.0] * (Config.EMBEDDING_DIMENSION - 1)
    assert store.search(query, limit=20, source_filter=["ramayana_iyd_dataset"])[0]["text"] == "target"
    store.close()


def test_grouped_and_partial_verse_numbers_remain_intact():
    normalized, members = verse_reference("16b, 17a")
    assert normalized == "16b,17a"
    assert members == ["16", "17"]
    assert verse_reference("3-5")[1] == ["3", "4", "5"]
