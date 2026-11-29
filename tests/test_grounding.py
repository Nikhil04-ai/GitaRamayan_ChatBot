import time
from unittest.mock import Mock

import pytest

from services.errors import EmbeddingUnavailable, GenerationUnavailable
from services.rag_service import RAGService
from services.scope import canonicalize_query_aliases, is_supported_question
from services.sources import passage_metadata
from utils.text_utils import normalize_citations


def service_with_answer(answer="Act without attachment [S1]."):
    row = {"source": "processed_gita", "chapter": "2", "verse": "47",
           "text": "Perform your duty without attachment to the result.", "explanation": "Commentary",
           "translation": "Perform your duty.", "score": 0.9,
           "metadata": passage_metadata("processed_gita", "2", "47")}
    store = Mock()
    store.get_collection_info.return_value = {"status": "available"}
    store.search.return_value = [row]
    store.get_by_verse_id.return_value = row
    api = Mock()
    api.get_embedding.return_value = [1.0] + [0.0] * 1023
    api.generate_answer.return_value = answer
    return RAGService(store, api)


def test_exact_reference_works_without_embedding_service():
    service = service_with_answer()
    service.api_client.get_embedding.side_effect = EmbeddingUnavailable()
    result = service.search_and_answer("Explain Gita 2.47")
    assert result["status"] == "ok"
    assert result["sources"][0]["reference"] == "Bhagavad Gita 2.47"
    assert result["sources"][0]["cited"] is True
    service.api_client.get_embedding.assert_not_called()
    context = service.api_client.generate_answer.call_args.args[1]
    assert "Translation\nPerform your duty." in context
    assert "Commentary\nCommentary" in context


@pytest.mark.parametrize("answer", ["Uncited claim", "Claim [S999]", "Claim [S1] [S0]", "Claim \u3010S999\u3011", "Claim \uff3bS0\uff3d"])
def test_invalid_citations_are_withheld(answer):
    result = service_with_answer(answer).search_and_answer("Explain Gita 2.47")
    assert result["status"] == "citation_invalid"
    assert answer not in result["answer"]
    assert result["sources"]


@pytest.mark.parametrize("answer", ["Act without attachment \u3010S1\u3011.", "Act without attachment \uff3bS1\uff3d.", "Act without attachment [ S1 ]."])
def test_equivalent_citation_brackets_are_normalized(answer):
    result = service_with_answer(answer).search_and_answer("Explain Gita 2.47")
    assert result["status"] == "ok"
    assert result["answer"] == "Act without attachment [S1]."
    assert result["citations"] == ["S1"]


def test_compound_citations_preserve_every_reference_for_validation():
    assert normalize_citations("Claim \u3010S1, S2\u3011") == "Claim [S1] [S2]"
    result = service_with_answer("Claim [S1, S999]").search_and_answer("Explain Gita 2.47")
    assert result["status"] == "citation_invalid"


def test_generation_outage_preserves_passages():
    service = service_with_answer()
    service.api_client.generate_answer.side_effect = GenerationUnavailable()
    result = service.search_and_answer("Explain Gita 2.47")
    assert result["status"] == "generation_unavailable"
    assert len(result["sources"]) == 1


def test_scope_supports_modern_applications_and_hindi():
    assert is_supported_question("What does Krishna teach about duty at a company?")
    assert is_supported_question("\u0930\u093e\u092e \u0915\u094c\u0928 \u0925\u0947?")
    assert is_supported_question("Hanuman kaun the?")
    assert not is_supported_question("What is a sandwich?")
    assert not is_supported_question("How do I configure a computer network?")


def test_context_limit_and_retrieval_only_skip_generation():
    service = service_with_answer()
    result = service.search_and_answer("Explain Gita 2.47", retrieval_only=True)
    assert result["status"] == "retrieved"
    assert result["sources"][0]["passage_id"] == "gita:2:47"
    service.api_client.generate_answer.assert_not_called()


def test_exact_reference_uses_word_boundaries_and_hindi_kanda():
    reference = RAGService._exact_reference("Explain Gita 2.47 while balancing work", None)
    assert reference["scripture"] == "gita"
    assert RAGService._exact_reference("\u0930\u093e\u092e\u093e\u092f\u0923 \u0905\u092f\u094b\u0927\u094d\u092f\u093e 1.1", None)["kanda"] == "ayodhya"


@pytest.mark.parametrize("question", ["Explain Gita 2.47.", "Explain Gita 2.47?", "Explain Gita 2.47!", "Gita 2.47"])
def test_terminal_punctuation_preserves_exact_reference(question):
    assert RAGService._exact_reference(question, None) == {
        "chapter": "2", "verse": "47", "scripture": "gita", "kanda": "",
    }


def test_malformed_or_multiple_references_are_not_treated_as_one_verse():
    assert RAGService._exact_reference("Explain Gita 2.47.1", None) is None
    assert RAGService._exact_reference("Compare Gita 2.47 and 2.20.", None) is None


def test_known_character_aliases_are_resolved_before_embedding():
    assert is_supported_question("Who was Raghava?")
    assert canonicalize_query_aliases("Who was Raghava?") == "Who was rama?"
    assert canonicalize_query_aliases("Raghavan") == "Raghavan"
    assert canonicalize_query_aliases("\u0930\u093e\u092e \u0915\u094c\u0928 \u0925\u0947?") == "\u0930\u093e\u092e \u0915\u094c\u0928 \u0925\u0947?"
    service = service_with_answer()
    service.search_and_answer("Who was Raghava?")
    assert service.api_client.get_embedding.call_args.args[0] == "who was rama?"
    assert service.api_client.generate_answer.call_args.args[0] == "Who was rama?"
