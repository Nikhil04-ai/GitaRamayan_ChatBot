import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest

from config import Config
from services.api_client import APIClient
from services.errors import EmbeddingUnavailable
from services.index_manager import cached_build_embeddings
from services.local_embeddings import embed_texts


def test_local_pooling_masks_padding_and_uses_query_prefix():
    tokenizer = Mock()
    tokenizer.encode_batch.return_value = [SimpleNamespace(ids=[1, 2, 0], attention_mask=[1, 1, 0], type_ids=[0, 0, 0])]
    session = Mock()
    session.get_inputs.return_value = [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]
    session.run.return_value = [np.asarray([[[1.0, 0.0], [1.0, 0.0], [0.0, 100.0]]])]
    with patch("services.local_embeddings._load_model", return_value=(session, tokenizer)):
        assert embed_texts(["Krishna"], "RETRIEVAL_QUERY") == [[1.0, 0.0]]
    tokenizer.encode_batch.assert_called_once_with(["query: Krishna"])
    assert set(session.run.call_args.args[1]) == {"input_ids", "attention_mask"}


def test_local_provider_needs_no_api_key_and_validates_dimension():
    config = SimpleNamespace(MISTRAL_API_KEY="", GROQ_API_KEY="", GEMINI_API_KEY="", OPENROUTER_API_KEY="",
                             EMBEDDING_PROVIDER="local", EMBEDDING_DIMENSION=384)
    api = APIClient(config)
    assert api.capabilities()["embeddings_configured"] is True
    with patch("services.local_embeddings.embed_texts", return_value=[[1.0] * 384]) as embed:
        assert len(api.get_embedding("Krishna")) == 384
        embed.assert_called_once_with(["Krishna"], "RETRIEVAL_QUERY")
    with patch("services.local_embeddings.embed_texts", return_value=[[1.0] * 1024]):
        with pytest.raises(EmbeddingUnavailable):
            api.get_embedding("Krishna")


def test_local_inference_obeys_the_request_deadline():
    config = SimpleNamespace(MISTRAL_API_KEY="", GROQ_API_KEY="", GEMINI_API_KEY="", OPENROUTER_API_KEY="",
                             EMBEDDING_PROVIDER="local", EMBEDDING_DIMENSION=384)
    api = APIClient(config)

    def stalled(*args):
        time.sleep(0.3)
        return [[1.0] * 384]

    with patch("services.local_embeddings.embed_texts", side_effect=stalled):
        started = time.monotonic()
        with pytest.raises(EmbeddingUnavailable):
            api.get_embedding("Krishna", deadline=started + 0.05)
        assert time.monotonic() - started < 0.2


def test_interrupted_embedding_build_reuses_completed_batches(tmp_path, monkeypatch):
    cache = tmp_path / "cache.db"
    texts = [f"Passage {index}" for index in range(35)]
    vector = [1.0] * Config.EMBEDDING_DIMENSION
    failing_api = Mock()
    failing_api.get_embeddings.side_effect = [[vector] * 32, EmbeddingUnavailable()]
    with pytest.raises(EmbeddingUnavailable):
        cached_build_embeddings(failing_api, texts, cache)
    with sqlite3.connect(cache) as connection:
        assert connection.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0] == 32
    api = Mock()
    api.get_embeddings.side_effect = lambda batch: [vector] * len(batch)
    assert len(cached_build_embeddings(api, texts, cache)) == 35
    api.get_embeddings.assert_called_once_with(texts[32:])
    monkeypatch.setattr(Config, "EMBEDDING_MODEL", "another-model")
    api.get_embeddings.reset_mock()
    cached_build_embeddings(api, texts, cache)
    assert api.get_embeddings.call_count == 2


def test_google_retry_delay_is_honored_within_deadline():
    config = SimpleNamespace(MISTRAL_API_KEY="", GROQ_API_KEY="", GEMINI_API_KEY="", OPENROUTER_API_KEY="")
    api = APIClient(config)
    throttled = Mock(status_code=429, headers={}, json=lambda: {"error": {"details": [{"retryDelay": "2s"}]}})
    success = Mock(status_code=200, json=lambda: {"ok": True})
    with patch("services.api_client.requests.post", side_effect=[throttled, success]), patch("services.api_client.time.sleep") as sleep:
        assert api._request("https://example.test", {}, {}, time.monotonic() + 10) == {"ok": True}
        sleep.assert_called_once_with(3.0)
