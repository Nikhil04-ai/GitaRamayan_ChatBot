import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import requests

from app import create_app
from services.api_client import APIClient
from services.errors import EmbeddingUnavailable, GenerationUnavailable


@pytest.fixture
def service():
    return Mock(search_and_answer=Mock(return_value={
        "status": "ok", "answer": "Example", "sources": [], "retrieval_score": 0,
    }))


@pytest.fixture
def client(service):
    return create_app({"TESTING": True, "SEARCH_RATE_LIMIT": 0}, service).test_client()


@pytest.mark.parametrize("payload", [None, [], 5, {}, {"question": None}, {"question": 5},
    {"question": " "}, {"question": "x" * 2001}, {"question": "Krishna", "source_filter": []},
    {"question": "Krishna", "source_filter": "unknown"}])
def test_invalid_search_payload(client, service, payload):
    response = client.post("/api/search", json=payload, content_type="application/json")
    assert response.status_code == 400
    service.search_and_answer.assert_not_called()


def test_public_index_write_route_removed(client):
    assert client.post("/api/initialize", json={"force_reload": True}).status_code == 404
    assert b'initDb' not in client.get("/").data


def test_rate_limit_is_app_scoped(service):
    client = create_app({"TESTING": True, "SEARCH_RATE_LIMIT": 1}, service).test_client()
    assert client.post("/api/search", json={"question": "Krishna"}).status_code == 200
    response = client.post("/api/search", json={"question": "Krishna"})
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"


def test_request_exception_is_redacted(client, service):
    service.search_and_answer.side_effect = RuntimeError("secret-key")
    response = client.post("/api/search", json={"question": "Krishna"})
    assert response.status_code == 503
    assert b"secret-key" not in response.data


def configured_api(provider="groq"):
    config = SimpleNamespace(MISTRAL_API_KEY="test-mistral", GROQ_API_KEY="", GEMINI_API_KEY="",
        OPENROUTER_API_KEY="", GROQ_MODEL="test", GEMINI_MODEL="test", LLM_MODEL="test",
        EMBEDDING_PROVIDER="mistral", EMBEDDING_MODEL="mistral-embed", REQUEST_TIMEOUT_SECONDS=1)
    setattr(config, provider.upper() + "_API_KEY", "test-secret")
    return APIClient(config)


@pytest.mark.parametrize("provider", ["groq", "gemini", "openrouter"])
def test_single_generation_provider(provider):
    api = configured_api(provider)
    data = {"choices": [{"message": {"content": "Answer"}}]}
    if provider == "gemini":
        data = {"candidates": [{"content": {"parts": [{"text": "Answer"}]}}]}
    with patch("services.api_client.requests.post", return_value=Mock(status_code=200, json=lambda: data)) as post:
        assert api.generate_answer("Question", "Context") == "Answer"
    assert "timeout" in post.call_args.kwargs
    assert "test-secret" not in post.call_args.args[0]


@pytest.mark.parametrize("question,language", [
    ("Explain Gita 2.47.", "English"),
    ("Gita 2.47 ka matlab kya hai?", "romanized Hindi (Hinglish), using Latin letters"),
    ("\u0917\u0940\u0924\u093e 2.47 \u0915\u093e \u0905\u0930\u094d\u0925?", "Hindi, using Devanagari letters"),
    ("Parlez de Rama", "the question's language and script"),
])
def test_generation_prompt_names_the_requested_language(question, language):
    assert f"Write the answer in {language}." in configured_api()._build_user_prompt(question, "[S1] Passage")


@pytest.mark.parametrize("bad_answer", ["Uncited answer", "Wrong source [S999]"])
def test_invalid_provider_citations_try_the_next_answer_provider(bad_answer):
    api = configured_api()
    api.gemini_api_key = "test-gemini"
    responses = [
        {"choices": [{"message": {"content": bad_answer}}]},
        {"candidates": [{"content": {"parts": [{"text": "Supported answer \u3010S1\u3011"}]}}]},
    ]
    with patch.object(api, "_request", side_effect=responses) as request:
        assert api.generate_answer("Question", "[S1] Passage") == "Supported answer [S1]"
    assert request.call_count == 2


def test_missing_and_invalid_embeddings_fail():
    api = configured_api()
    api.mistral_api_key = "your_mistral_api_key_here"
    with pytest.raises(EmbeddingUnavailable):
        api.get_embedding("Krishna")
    for vectors in ([], [[0] * 1024], [[1] * 1023], [[float("nan")] * 1024]):
        with pytest.raises(EmbeddingUnavailable):
            api.validate_embeddings(vectors, 1)


def test_batch_retries_malformed_provider_output_and_accepts_per_item_abstention():
    api = configured_api()
    api.gemini_api_key = "test-gemini"
    responses = [
        {"choices": [{"message": {"content": "Invalid JSON"}}]},
        {"candidates": [{"content": {"parts": [{"text": '{"answers":["Answer [S1].","INSUFFICIENT_EVIDENCE"]}'}]}}]},
    ]
    with patch.object(api, "_request", side_effect=responses) as request:
        answers = api.generate_batch(["Q1", "Q2"], "[S1] First\n[S2] Second", time.monotonic() + 10)
    assert answers == ["Answer [S1].", "INSUFFICIENT_EVIDENCE"]
    assert request.call_args_list[0].args[2]["response_format"] == {"type": "json_object"}


def test_embedding_batch_must_be_complete():
    api = configured_api()
    with patch.object(api, "_request", return_value={"data": []}):
        with pytest.raises(EmbeddingUnavailable):
            api.get_embeddings(["one", "two"])


def gemini_embedding_api():
    api = configured_api("gemini")
    api.embedding_provider = "gemini"
    api.config.EMBEDDING_MODEL = "gemini-embedding-001"
    api.mistral_api_key = ""
    return api


def test_gemini_embeddings_batch_in_order_and_use_document_task():
    api = gemini_embedding_api()
    texts = [f"Passage {number}" for number in range(65)]

    def embed(url, headers, payload, deadline, attempts):
        assert url.endswith("/models/gemini-embedding-001:batchEmbedContents")
        assert headers == {"x-goog-api-key": "test-secret"}
        assert "test-secret" not in url
        for request in payload["requests"]:
            assert request["taskType"] == "RETRIEVAL_DOCUMENT"
            assert request["outputDimensionality"] == 1024
        return {"embeddings": [{"values": [int(request["content"]["parts"][0]["text"].split()[-1]) + 1] * 1024}
                               for request in payload["requests"]]}

    with patch.object(api, "_request", side_effect=embed) as request:
        vectors = api.get_embeddings(texts)
    assert request.call_count == 2
    assert [vector[0] for vector in vectors] == list(range(1, 66))
    assert api.capabilities()["embeddings_configured"] is True


def test_gemini_query_uses_retrieval_query_task_and_shared_deadline():
    api = gemini_embedding_api()
    deadline = time.monotonic() + 1
    with patch.object(api, "_request", return_value={"embeddings": [{"values": [1] * 1024}]}) as request:
        assert len(api.get_embedding("Krishna", deadline=deadline)) == 1024
    assert request.call_args.args[2]["requests"][0]["taskType"] == "RETRIEVAL_QUERY"
    assert request.call_args.args[3] == deadline


@pytest.mark.parametrize("response", [
    {}, {"embeddings": []}, {"embeddings": [{"values": [1] * 1023}]},
    {"embeddings": [{"values": [0] * 1024}]},
    {"embeddings": [{"values": [float("nan")] * 1024}]},
])
def test_gemini_invalid_embeddings_are_rejected(response):
    api = gemini_embedding_api()
    with patch.object(api, "_request", return_value=response):
        with pytest.raises(EmbeddingUnavailable):
            api.get_embedding("Krishna")


def test_gemini_missing_key_never_falls_back_to_mistral():
    api = gemini_embedding_api()
    api.gemini_api_key = ""
    api.mistral_api_key = "test-mistral"
    assert api.capabilities()["embeddings_configured"] is False
    with patch.object(api, "_request") as request:
        with pytest.raises(EmbeddingUnavailable):
            api.get_embedding("Krishna")
        request.assert_not_called()


def test_stalled_provider_obeys_deadline():
    api = configured_api()
    def stalled(*args, **kwargs):
        time.sleep(0.3)
        raise requests.Timeout("synthetic-secret")
    with patch("services.api_client.requests.post", side_effect=stalled):
        started = time.monotonic()
        with pytest.raises(GenerationUnavailable):
            api.generate_answer("Question", "Context", deadline=started + 0.05)
        assert time.monotonic() - started < 0.2
