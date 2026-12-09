import time
from unittest.mock import Mock

import pytest

from config import Config
from services.document_processor import DocumentProcessor
from services.errors import EmbeddingUnavailable, GenerationUnavailable
from services.faiss_vector_store import FaissVectorStore
from services.rag_service import RAGService, numbered_questions
from services.topic_passages import topic_references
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
    store.get_character_profiles.return_value = []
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
    assert result["status"] == "passage_preview" and result["retryable"]
    assert "Perform your duty." in result["display_answer"]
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


@pytest.fixture
def character_service(tmp_path):
    store = FaissVectorStore(embedding_dim=2, index_file=tmp_path / "vector_index.faiss",
                             db_file=tmp_path / "metadata.db", read_only=False)
    processor = DocumentProcessor()
    for source in ("ramayana_characters", "mahabharata_characters"):
        records = processor.process_json_file(Config.DATA_DIR / Config.get_data_files()[source], source)
        store.add_documents([{**record, "embedding": [1.0, 0.0]} for record in records])
    service = RAGService(store, Mock())
    yield service
    service.close()


@pytest.mark.parametrize(("question", "answer_terms", "sources"), [
    ("who father of ram", ("King Dasharatha",), ("ramayana:character:dasharatha",)),
    ("how many brother of ram", ("three", "Bharata", "Lakshmana", "Shatrughna"),
     ("ramayana:character:dasharatha",)),
    ("How many brothers does Rama have?", ("three", "Bharata", "Lakshmana", "Shatrughna"),
     ("ramayana:character:dasharatha",)),
    ("how many child of ram", ("two", "Lava", "Kusha"), ("ramayana:character:lava", "ramayana:character:kusha")),
    ("how many brother of pandu", ("two half-brothers", "Dhritarashtra", "Vidura"), ("mahabharata:adi-parva:106",)),
    ("arjun is pandav of karuv", ("third Pandava", "Mahabharata"), ("mahabharata:character:arjuna",)),
    ("arjun is pandava brothers or karava", ("third Pandava",), ("mahabharata:character:arjuna",)),
    ("arjun related to mahabahat of ramayan \\", ("Mahabharata",), ("mahabharata:character:arjuna",)),
])
def test_character_facts_use_the_right_relationship_and_sources(character_service, question, answer_terms, sources):
    result = character_service.search_and_answer(question)
    assert result["status"] == "ok"
    assert result["retrieval_method"] == "character_fact"
    assert all(term in result["answer"] for term in answer_terms)
    assert tuple(row["passage_id"] for row in result["sources"]) == sources
    assert all(row["cited"] for row in result["sources"])
    character_service.api_client.get_embedding.assert_not_called()
    character_service.api_client.generate_answer.assert_not_called()


@pytest.mark.parametrize("question", [
    "give me all name of pandav",
    "give me all name of all pandav brother",
    "Pandava brothers name",
    "What are the names of the Pandavas?",
])
def test_pandava_list_cites_each_membership(character_service, question):
    result = character_service.search_and_answer(question)
    assert result["status"] == "ok"
    assert result["citations"] == ["S1", "S2", "S3", "S4", "S5"]
    names = ("Yudhishthira", "Bhima", "Arjuna", "Nakula", "Sahadeva")
    for number, (name, source) in enumerate(zip(names, result["sources"]), start=1):
        assert f"{name} [S{number}]" in result["answer"]
        assert source["passage_id"] == f"mahabharata:character:{name.lower()}"
        assert source["cited"]


@pytest.mark.parametrize(("question", "scripture", "name"), [
    ("who is ram tell me", "ramayana", "rama"),
    ("who is ram", "ramayana", "rama"),
    ("who is hanuman", "ramayana", "hanuman"),
    ("Hanuman kaun the?", "ramayana", "hanuman"),
    ("राम कौन थे?", "ramayana", "rama"),
    ("Who is Arjuna in the Mahabharata?", "mahabharata", "arjuna"),
    ("who is krishna", "mahabharata", "krishna"),
])
def test_identity_questions_use_the_matching_profile_first(character_service, question, scripture, name):
    result = character_service.search_and_answer(question, retrieval_only=True)
    assert result["status"] == "retrieved"
    assert result["retrieval_method"] == "character_profile"
    assert result["sources"][0]["passage_id"] == f"{scripture}:character:{name}"
    character_service.api_client.get_embedding.assert_not_called()


def test_character_facts_respect_filters_and_require_complete_evidence(character_service, monkeypatch):
    filtered = character_service.search_and_answer("how many brother of pandu", ["ramayana_characters"])
    assert filtered["status"] == "no_results"
    get_profiles = character_service.vector_store.get_character_profiles
    monkeypatch.setattr(character_service.vector_store, "get_character_profiles",
                        lambda ids, **options: get_profiles(ids, **options)[:-1])
    incomplete = character_service.search_and_answer("how many child of ram")
    assert incomplete["status"] == "no_results"
    character_service.api_client.generate_answer.assert_not_called()


@pytest.mark.parametrize(("question", "expected"), [
    ("how many brother of pandav's", "five Pandava"),
    ("pandava ke kitne bhai the", "paanch Pandava"),
    ("arjun is pandav or karav", "third Pandava"),
    ("arjun pandav hai ya karav hai", "teesre Pandava"),
    ("bhisam pitama ki kya pradigya thi", "brahmacharya"),
    ("who is arjun", "archer"),
])
def test_chat_transcript_character_answers(character_service, question, expected):
    result = character_service.search_and_answer(question)
    assert result["status"] == "ok"
    assert expected in result["display_answer"]
    assert "[S" not in result["display_answer"]
    assert all(source["cited"] for source in result["sources"])
    character_service.api_client.generate_answer.assert_not_called()


@pytest.mark.parametrize(("question", "ref"), [
    ("Bhagwan ki ichha hai toh bure karmon ke liye zimmedar kaise hai?", "18.63"),
    ("Agar atma kabhi marti nahi hai toh hatya karna paap kyun hai?", "16.2"),
    ("Karm ke phal aur goals ya ambition rakhna galat hai kya?", "2.47"),
    ("Bhagwan sabhi se saman prem karte hain toh adharmiyon ko dand kyun?", "9.29"),
    ("Sab kuch maya hai toh kartavya kyun nibhayein? Kya Gita aisa kehti hai?", "3.8"),
    ("Arjuna ko yudh karne ko kyun kaha? Kya ye ahimsa ke viruddh hai?", "2.31"),
    ("Krishna dharma nibhane aur dharmon ko tyagne ko kyun kehte hain?", "18.66"),
    ("Prakriti hi saare karm karti hai toh insaan ko phal kyun milta hai?", "13.21"),
    ("Shri Ram ne Bali ko chhipkar kyun maara?", "kishkindha:18.40"),
    ("Mata Sita nirdosh thi toh unhe Agni Pariksha kyun deni padi?", "yuddha:118.17"),
    ("Lakshmana ne Shurpanakha ki naak kyun kaati?", "aranya:18.17"),
    ("Ramayana mein achha raja aur achha pati hone ke kartavya ka kya sambandh hai?", "yuddha:116.19"),
])
def test_transcript_routes_to_relevant_passages(question, ref):
    assert is_supported_question(question)
    assert ref in {reference for _, reference in topic_references(question)}


def test_eight_question_paste_preserves_followups_and_scopes_evidence(monkeypatch):
    parts = [
        "Kya Valmiki Ramayana mein Lakshman Rekha ka zikr hai? Agar nahi, toh ye kahani kahan milti hai?",
        "Kya Shabari ne jhoothe ber khilaye? Original Sanskrit text se prove karo.",
        "Valmiki Ramayana aur Ramcharitmanas mein Sita ki Agni Pariksha mein kya antar hai?",
        "Kya Ravana ne asli Sita ka haran kiya tha ya Maya Sita ka?",
        "Kya Valmiki Ramayana mein Ahilya patthar ban gayi thi?",
        "Kya Uttar Kanda original Valmiki Ramayana ka hissa tha? Traditional aur scholarly perspectives batao.",
        "Valmiki Ramayana mein Ram ko manushya ya Bhagwan ke roop mein dikhaya gaya hai?",
        "Valmiki Ramayana aur Ramcharitmanas mein Shambuka ki kahani ka kya antar hai?",
    ]
    text = parts[0] + "".join(f" {n} {q}" for n, q in enumerate(parts[1:], 12))
    assert numbered_questions(text) == list(enumerate(parts, 11))
    assert not numbered_questions("Compare Gita 2.47 and 18.66. Are they consistent?")
    service = service_with_answer()
    prepared = service.search_and_answer(text, retrieval_only=True)
    sections = prepared["sections"]
    assert len(sections) == 8
    assert all(part["retrieval_method"] == "topic" and part["sources"] for part in sections)
    readings = [{s["passage_id"] for s in part["sources"]} for part in sections]
    assert "manas-line" in readings[0] and "shabari-sanskrit" in readings[1]
    assert {"manas-shadow", "manas-fire"} <= readings[2]
    assert {"shambuka-valmiki", "shambuka-manas"} <= readings[7]
    result = service.search_and_answer(text)
    assert result["status"] == "ok"
    assert all(part["citations"] for part in result["sections"])
    assert "मया तु" in result["sections"][1]["display_answer"]
    service.api_client.generate_batch.assert_not_called()
    monkeypatch.setattr("services.rag_service.study_answer", lambda q, sources: None)
    answers = [f"Answer [{part['sources'][0]['citation_id']}]." for part in sections]
    answers[0] = answers[-1]  # Valid citation number, wrong question.
    service.api_client.generate_batch.return_value = answers
    result = service.search_and_answer(text)
    assert result["status"] == "partial"
    assert result["sections"][0]["status"] == "citation_invalid"
    assert all(s["status"] == "ok" for s in result["sections"][1:])
    assert "[S" not in result["display_answer"]
    service.api_client.generate_batch.assert_called_once()


def test_mixed_batch_remaps_fact_citations_and_respects_source_filter(character_service):
    result = character_service.search_and_answer("1. who father of ram? 2. pandava ke kitne bhai the?")
    assert result["status"] == "ok"
    assert result["sections"][1]["citations"] == ["S2", "S3", "S4", "S5", "S6"]
    result = character_service.search_and_answer("Shri Ram ne Bali ko chhipkar kyun maara?", ["processed_gita"])
    assert result["status"] == "no_results" and not result["sources"]


def test_empty_brackets_and_unsupported_answers_are_clean():
    result = service_with_answer("Claim [\u200b] [S1].").search_and_answer("Explain Gita 2.47")
    assert result["display_answer"] == "Claim."
    result = service_with_answer("INSUFFICIENT_EVIDENCE").search_and_answer("Explain Gita 2.47")
    assert result["status"] == "no_results" and not result["sources"]


def test_topic_lookup_respects_explicit_work_and_user_filter():
    service = service_with_answer()
    for question, selected in [("According to the Ramayana, are ambition and karma compatible?", None),
                               ("What does Gita 2.47 mean?", ["ramayana_iyd_dataset"])]:
        result = service.search_and_answer(question, selected)
        assert result["status"] == "no_results" and not result["sources"]
    service.api_client.generate_answer.assert_not_called()


@pytest.mark.parametrize(("question", "expected"), [
    ("Pandav kitne the?", "paanch"), ("Paanchon Pandav ke naam batao", "Sahadeva"),
    ("Pandavon ke bhai kitne the?", "paanch"), ("Mujhe sabhi Pandav ke naam bataiye", "Nakula"),
    ("Pandu ke kitne bhai the?", "Vidura"), ("Ram ke kul kitne bhaai the?", "Shatrughna"),
])
def test_hinglish_family_questions_without_generation(character_service, question, expected):
    result = character_service.search_and_answer(question)
    assert result["status"] == "ok" and expected in result["display_answer"]
    character_service.api_client.generate_answer.assert_not_called()


def test_followup_uses_the_previous_subject_and_new_questions_replace_it(character_service):
    previous = character_service.search_and_answer("Bhishma ki pratigya kya thi?")["context_question"]
    result = character_service.search_and_answer("Unhone aisa kyun kiya?", previous_question=previous)
    assert "Satyavati ke pita" in result["display_answer"]
    assert result["sources"][0]["passage_id"] == "mahabharata:adi-parva:100"
    other = character_service.search_and_answer("Who is Rama?", previous_question=previous)
    assert other["context_question"] == "Who is Rama?"
    family = character_service.search_and_answer("How many brothers did he have?", previous_question=other["context_question"])
    assert "three brothers" in family["display_answer"]
    assert character_service.search_and_answer("Who is his father?", previous_question="Compare Rama and Hanuman")["status"] == "needs_clarification"
    assert character_service.search_and_answer("Unhone aisa kyun kiya?")["status"] == "out_of_scope"


def test_conversation_benchmark_uses_returned_context_and_citations(character_service):
    import json
    from config import Config
    from evaluate import evaluate

    cases = json.loads((Config.BASE_DIR / "evaluation/conversations.json").read_text(encoding="utf-8"))
    rows = evaluate(character_service, cases)["results"]
    assert all(row["expected_status_match"] and row["citation_ids_valid"] for row in rows)
    assert all(row["followup_passed"] for row in rows if "follows" in row)
    character_service.api_client.generate_answer.assert_not_called()


def test_outage_batch_keeps_a_direct_verse_and_a_retryable_preview():
    service = service_with_answer()
    service.api_client.generate_batch.side_effect = GenerationUnavailable()
    result = service.search_and_answer("1. Gita 2.47 2. Explain Gita 2.47")
    direct, preview = result["sections"]
    assert direct["status"] == "ok" and direct["display_answer"] == "Perform your duty."
    assert preview["retryable"] and "Passage preview" in preview["answer"]
    assert preview["sources"][0]["citation_id"] == "S2"


def test_count_evaluator_rejects_a_valid_citation_that_does_not_prove_the_total():
    from evaluate import evaluate
    reference = "ramayana:ayodhya:16:32"
    case = {"id": "partial", "question": "How many brothers did Rama have?", "language": "en",
            "count_check": {"disposition": "unknown"}, "expected_passages": [reference], "expected_status": "no_results"}
    service = Mock()
    service.search_and_answer.return_value = {
        "status": "ok", "answer": "Rama had one brother [S1].", "citations": ["S1"],
        "sources": [{"passage_id": reference, "citation_id": "S1", "text": "Lakshmana, Rama's younger brother."}]}
    report = evaluate(service, [case])
    assert report["citation_id_validity"] == 1 and report["family_count_support_rate"] == 0
