from unittest.mock import Mock

import pytest

from services.rag_service import RAGService
from services.sources import passage_metadata
from services.topic_passages import topic_references


@pytest.mark.parametrize(("question", "passage_id", "claim"), [
    ("Why did Rama agree to go into exile?", "ramayana:ayodhya:19:8", "honor Dasharatha's promise"),
    ("राम वनवास जाने के लिए क्यों तैयार हुए?", "ramayana:ayodhya:19:8", "दशरथ का वचन निभाने"),
    ("Ram vanvas jane ke liye kyun maan gaye?", "ramayana:ayodhya:19:8", "Dasharatha ka vachan nibhane"),
    ("Why did Sita insist on going to the forest with Rama?", "ramayana:ayodhya:27:4", "shares her husband's fate"),
    ("सीता राम के साथ वन क्यों जाना चाहती थीं?", "ramayana:ayodhya:27:4", "पति के भाग्य की सहभागी"),
    ("Sita Ram ke saath vanvas kyun jana chahti thi?", "ramayana:ayodhya:27:4", "pati ke bhaagya mein saajhedaar"),
    ("Why did Hanuman show Rama's ring to Sita?", "ramayana:sundara:36:3", "gain her trust"),
    ("हनुमान ने सीता को राम की अंगूठी क्यों दिखाई?", "ramayana:sundara:36:3", "उनका विश्वास जीत"),
    ("Hanuman ne Sita ko Ram ki anguthi kyun dikhayi?", "ramayana:sundara:36:3", "vishwas jeet"),
])
def test_ramayana_episode_returns_a_cited_answer_in_the_question_language(question, passage_id, claim):
    store = Mock()
    store.get_collection_info.return_value = {"status": "available"}

    def lookup(chapter, verse, *, scripture, kanda, source_filter):
        return {
            "chapter": chapter,
            "verse": verse,
            "source": "ramayana_iyd_dataset",
            "translation": "The indexed translation for this verse.",
            "metadata": passage_metadata("ramayana_iyd_dataset", chapter, verse, kanda),
        }

    store.get_by_verse_id.side_effect = lookup
    api = Mock()
    result = RAGService(store, api).search_and_answer(question)

    assert result["status"] == "ok"
    assert result["retrieval_method"] == "topic"
    assert claim in result["display_answer"]
    assert passage_id in {source["passage_id"] for source in result["sources"] if source["cited"]}
    api.get_embedding.assert_not_called()
    api.generate_answer.assert_not_called()


@pytest.mark.parametrize("question", [
    "How long was Rama in exile?",
    "Why did Rama agree to exile in the Ramcharitmanas?",
    "रामचरितमानस में राम ने वनवास क्यों स्वीकार किया?",
])
def test_episode_lookup_respects_question_intent_and_edition(question):
    assert not topic_references(question)
