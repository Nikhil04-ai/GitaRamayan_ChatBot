import concurrent.futures
from contextlib import nullcontext
import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from config import Config
from services.errors import EmbeddingUnavailable
from services.faiss_vector_store import FaissVectorStore
from services.index_manager import activate_release, active_directory, active_release, build_index, rollback, validate_release


class FixtureProcessor:
    source_manifest = [{"fixture": True}]
    required_sources = ["processed_gita"]

    def __init__(self, count=4):
        self.count = count

    def process_all_files(self):
        return [{"source": "processed_gita", "text": f"Passage {i}", "chapter": "1", "verse": str(i+1)}
                for i in range(self.count)]


class FixtureEmbeddings:
    def get_embeddings(self, texts):
        vectors = []
        for text in texts:
            vector = [0.0] * Config.EMBEDDING_DIMENSION
            vector[int(text.split()[-1]) % Config.EMBEDDING_DIMENSION] = 1.0
            vectors.append(vector)
        return vectors


@pytest.fixture
def release(tmp_path, monkeypatch):
    root = tmp_path / "indexes"
    monkeypatch.setattr(Config, "INDEX_DIR", root)
    build_index(root=root, api_client=FixtureEmbeddings(), processor=FixtureProcessor())
    return root


def test_release_is_valid_and_read_only(release):
    manifest = validate_release(active_directory(release))
    assert manifest["document_count"] == 4
    store = FaissVectorStore()
    assert store.get_collection_info()["points_count"] == 4
    assert store.get_by_verse_id("1", "1")["text"] == "Passage 0"
    with pytest.raises(RuntimeError):
        store.add_documents([])
    store.close()


def test_release_rejects_different_embedding_provider(release, monkeypatch):
    directory = active_directory(release)
    manifest = validate_release(directory)
    assert manifest["embedding_provider"] == Config.EMBEDDING_PROVIDER
    other_provider = "mistral" if Config.EMBEDDING_PROVIDER == "gemini" else "gemini"
    monkeypatch.setattr(Config, "EMBEDDING_PROVIDER", other_provider)
    with pytest.raises(ValueError, match="Incompatible index manifest"):
        validate_release(directory)


def test_local_release_rejects_a_different_model_revision(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "EMBEDDING_PROVIDER", "local")
    monkeypatch.setattr(Config, "EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
    monkeypatch.setattr(Config, "EMBEDDING_DIMENSION", 384)
    root = tmp_path / "indexes"
    build_index(root=root, api_client=FixtureEmbeddings(), processor=FixtureProcessor())
    directory = active_directory(root)
    assert validate_release(directory)["embedding_revision"] == Config.LOCAL_MODEL_REVISION
    monkeypatch.setattr(Config, "LOCAL_MODEL_REVISION", "changed-revision")
    with pytest.raises(ValueError, match="Incompatible local embedding model"):
        validate_release(directory)


@pytest.mark.parametrize("failure", ["embedding", "save", "empty"])
def test_failed_build_preserves_current_release(release, failure):
    previous = active_directory(release)
    api = FixtureEmbeddings()
    processor = FixtureProcessor()
    if failure == "embedding":
        api.get_embeddings = lambda texts: []
    if failure == "empty":
        processor.count = 0
    with patch.object(FaissVectorStore, "save", side_effect=OSError("disk full")) if failure == "save" else nullcontext():
        with pytest.raises((ValueError, EmbeddingUnavailable, OSError)):
            build_index(True, release, api, processor)
    assert active_directory(release) == previous
    assert validate_release(previous)["document_count"] == 4


def test_mismatched_or_corrupt_replacement_is_rejected(release):
    import shutil
    previous = active_directory(release)
    bad = release / "bad"
    shutil.copytree(previous, bad)
    with sqlite3.connect(bad / "metadata.db") as db:
        db.execute("DELETE FROM docs WHERE id=0")
    with pytest.raises(ValueError):
        activate_release(bad, release)
    assert active_directory(release) == previous
    (bad / "vector_index.faiss").write_bytes(b"corrupt")
    with pytest.raises(ValueError):
        validate_release(bad)


def test_activation_and_rollback_refresh_existing_reader(release):
    store = FaissVectorStore()
    assert store.get_collection_info()["points_count"] == 4
    first = active_directory(release)
    build_index(True, release, FixtureEmbeddings(), FixtureProcessor(6))
    assert store.get_collection_info()["points_count"] == 6
    rollback(release)
    assert active_directory(release) == first
    assert store.get_collection_info()["points_count"] == 4
    store.close()


def test_parallel_reads_during_activation(release):
    store = FaissVectorStore()
    build_index(True, release, FixtureEmbeddings(), FixtureProcessor(6))
    def read():
        return [store.get_collection_info()["points_count"] for _ in range(200)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        reads = [pool.submit(read) for _ in range(3)]
        for _ in range(40):
            rollback(release)
        observed = [n for future in reads for n in future.result()]
    assert set(observed) <= {4, 6}
    store.close()


def test_missing_release_does_not_create_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "INDEX_DIR", tmp_path / "missing")
    store = FaissVectorStore()
    assert store.get_collection_info()["status"] == "unavailable"
    assert not (tmp_path / "missing").exists()


def test_pointer_read_retries_windows_sharing_violation(release):
    original = Path.read_text
    attempts = []
    def interrupted(path, *args, **kwargs):
        if path.name == "active.json":
            attempts.append(path)
            if len(attempts) == 1:
                raise PermissionError("Simulated Windows sharing violation")
        return original(path, *args, **kwargs)
    with patch.object(Path, "read_text", interrupted):
        directory, pointer = active_release(release)
    assert len(attempts) == 2
    assert directory.name == pointer["build_id"]


def test_malformed_active_pointer_is_unavailable(release):
    (release / "active.json").write_text("[]", encoding="utf8")
    store = FaissVectorStore()
    assert store.get_collection_info()["status"] == "unavailable"
    store.close()
