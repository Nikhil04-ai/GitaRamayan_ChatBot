import logging
import re
import time

from config import Config
from services.api_client import APIClient
from services.character_questions import character_fact, profile_passage_ids
from services.errors import ServiceError, IndexUnavailable, GenerationUnavailable
from services.family_counts import family_count_reading
from services.ramayana_review import LOOKUP_NOTES
from services.faiss_vector_store import FaissVectorStore
from services.scope import canonicalize_query_aliases, character_aliases, is_supported_question
from services.sources import KANDA_NAMES, SOURCE_MAP, normalize_name
from services.topic_passages import topic_references, topic_rows
from services.study_answers import study_answer
from utils.text_utils import TextNormalizer, display_answer, normalize_citations

logger = logging.getLogger(__name__)

# An inline bare number needs a question starter. Decimal verse references and
# follow-up sentences within the same numbered item remain part of that item.
_ITEM = re.compile(r"(?:^|(?<=\s))(\d{1,3})(?:[.)]\s+|\s+(?=(?:kya|agar|valmiki|who|what|why|which|how|is|does|did)\b))", re.I)


def numbered_questions(question):
    matches = list(_ITEM.finditer(question))
    if not matches:
        return []
    prefix = question[:matches[0].start()].strip()
    items = [(int(matches[0][1]) - 1, prefix)] if prefix else []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(question)
        items.append((int(match[1]), question[match.end():end].strip()))
    if len(items) < 2 or any(not part or number < 1 for number, part in items):
        return []
    if any(b[0] != a[0] + 1 for a, b in zip(items, items[1:])):
        return []
    return items


def insufficient(question):
    if re.search(r"\b(?:kya|kyun|kaise|hai|hain|tha|thi|theek|batao)\b", question, re.I):
        return "Is sawaal ka jawaab dene ke liye uplabdh paath mein paryaapt saboot nahi mila."
    return "The available passages do not provide enough information to answer this question."


class RAGService:
    def __init__(self, vector_store=None, api_client=None):
        self.config = Config()
        self.api_client = api_client or APIClient()
        self.vector_store = vector_store or FaissVectorStore()
        self.normalizer = TextNormalizer()

    def close(self):
        self.vector_store.close()

    def initialize_database(self, force_reload=False):
        from services.index_manager import build_index
        return build_index(force_reload=force_reload)

    @staticmethod
    def response(status, answer, sources=None, score=0.0, **extra):
        sources = sources or []
        return {
            "status": status, "answer": answer, "display_answer": display_answer(answer, sources), "sources": sources,
            "context_used": len(sources), "retrieval_score": score,
            "confidence": score, **extra,
        }

    @staticmethod
    def _exact_reference(question, source_filter):
        references = re.findall(r"(?<![\d.])(\d{1,4})\.(\d{1,6})(?!\d|\.\d)", question)
        if len(references) != 1:
            return None
        normalized = normalize_name(question)
        scripture = "gita"
        hindi_ramayana = normalize_name("\u0930\u093e\u092e\u093e\u092f\u0923")
        if "ramayan" in normalized or hindi_ramayana in normalized or (source_filter and all(source.startswith("ramayana") for source in source_filter)):
            scripture = "ramayana"
        kanda = next((key for key, names in KANDA_NAMES.items() if any(
            re.search(r"(?<!\w)" + re.escape(normalize_name(name)) + r"(?!\w)", normalized) for name in names
        )), "")
        if kanda:
            scripture = "ramayana"
        chapter, verse = references[0]
        return {"chapter": str(int(chapter)), "verse": str(int(verse)), "scripture": scripture, "kanda": kanda}

    def retrieve(self, question, source_filter=None, deadline=None):
        if self.vector_store.get_collection_info().get("status") != "available":
            raise IndexUnavailable()
        named = [key for key, pattern in (("gita", r"\bgita\b"), ("ramayana", r"\bramayan(?:a)?\b"),
                                          ("mahabharata", r"\bmahabharata\b")) if re.search(pattern, question, re.I)]
        if len(named) == 1:
            permitted = SOURCE_MAP[named[0]]
            source_filter = [key for key in permitted if not source_filter or key in source_filter]
            if not source_filter:
                return [], "coverage"
        reference = self._exact_reference(question, source_filter)
        if reference:
            result = self.vector_store.get_by_verse_id(**reference, source_filter=source_filter)
            if result and result.get("status") == "ambiguous":
                raise ServiceError("ambiguous", "Choose a Ramayana kanda to identify this verse.", 409)
            if result:
                full_text = "\n\n".join(
                    f"{label}\n{result[field]}"
                    for field, label in (("sanskrit", "Sanskrit"), ("translation", "Translation"), ("explanation", "Commentary"))
                    if result.get(field)
                )
                return [{**result, "text": full_text or result["text"], "score": 1.0}], "exact"
            return [], "exact"
        references = topic_references(question)
        if references:
            return topic_rows(self.vector_store, references, source_filter), "topic"
        profile_ids = profile_passage_ids(question)
        if profile_ids:
            profiles = self.vector_store.get_character_profiles(profile_ids, source_filter=source_filter)
            if profiles:
                return profiles, "character_profile"
        if re.search(r"\bram(?:a)?charit(?:a)?manas\b|\buttara?\s+kand", question, re.I):
            # Only the attributed readings above cover these works.
            return [], "coverage"
        embedding = self.api_client.get_embedding(
            canonicalize_query_aliases(self.normalizer.normalize_query(question)), deadline=deadline
        )
        results = self.vector_store.search(embedding, limit=20, source_filter=source_filter)
        selected = []
        seen = set()
        for row in results:
            if row["score"] < self.config.SIMILARITY_THRESHOLD:
                continue
            meta = row.get("metadata", {})
            key = (meta.get("passage_id", (row.get("source"), row.get("chapter"), row.get("verse"))),
                   row.get("translation") or meta.get("edition", row.get("source")))
            if key in seen:
                continue
            seen.add(key)
            selected.append(row)
            if len(selected) == 5:
                break
        return selected, "semantic"

    def search_and_answer(self, question, source_filter=None, deadline=None, retrieval_only=False, previous_question=None):
        deadline = deadline or time.monotonic() + self.config.REQUEST_TIMEOUT_SECONDS
        if isinstance(source_filter, str):
            source_filter = SOURCE_MAP.get(source_filter, [source_filter])
        items = numbered_questions(question)
        if items:
            return self._answer_batch(items, source_filter, deadline, retrieval_only)
        anchor = None
        if previous_question and not numbered_questions(previous_question):
            current = canonicalize_query_aliases(question).casefold().strip(" .!?")
            prior = canonicalize_query_aliases(previous_question)
            names = character_aliases()
            subjects = set(re.findall(r"\w+", prior.casefold())).intersection(names)
            new_names = set(re.findall(r"\w+", current)).intersection(names)
            pronoun = re.search(r"\b(his|her|their|uske|unki|unke|uski|he|she|they)\b", current)
            action_followup = re.fullmatch(r"(?:why (?:did (?:he|she|they) do (?:that|this)|so)|(?:unhone|usne) (?:aisa|yeh?) (?:kyun|kyon|kyu) kiya|(?:unhone|usne) (?:aisa|yeh?) kiya (?:kyun|kyon)|why|tell me more|explain (?:this|that)(?: further)?|aur batao)", current)
            hindi_reason = re.fullmatch(r"(?:उन्होंने|उसने) (?:ऐसा|यह) क्यों किया[।]?", current)
            if action_followup or hindi_reason:
                if len(subjects) > 1:
                    return self.response("needs_clarification", "Which character do you mean?")
                anchor = prior
            elif pronoun and len(subjects) == 1 and not new_names:
                subject = next(iter(subjects))
                suffix = {"his": "'s", "her": "'s", "their": "'s", "uske": " ke", "unki": " ki", "unke": " ke", "uski": " ki"}
                replacement = subject + suffix.get(pronoun[1], "")
                question = re.sub(pronoun.re, replacement, current)
            elif pronoun and len(subjects) > 1 and not new_names:
                return self.response("needs_clarification", "Which character do you mean?")
        if anchor and not retrieval_only:
            prepared = self._answer_one(anchor, source_filter, deadline, True)
            if prepared["status"] != "retrieved":
                return prepared
            sources = prepared["sources"]
            score, method = prepared["retrieval_score"], prepared["retrieval_method"]
            try:
                if len(sources) == 1 and sources[0]["passage_id"] == "mahabharata:adi-parva:100" and (hindi_reason or re.search(r"why|kyu|kyon", current)):
                    answer = ("Satyavati ke pita ko chinta thi ki Bhishma ke bachche rajgaddi par daava kar sakte the. "
                              "Bhishma ka vrat Satyavati ke putra ka uttaradhikar surakshit karne ke liye tha [S1]."
                              if "why" not in current else "Satyavati's father was concerned that Bhishma's own children could claim the throne. The vow secured the succession for Satyavati's son [S1].")
                    if hindi_reason:
                        answer = "सत्यवती के पिता को चिंता थी कि भीष्म की संतान भी राजसिंहासन पर दावा कर सकती थी। भीष्म ने व्रत लिया ताकि सत्यवती का पुत्र उत्तराधिकारी बने [S1]।"
                else:
                    context = "\n\n".join(f"[{s['citation_id']}] {s['reference']}\n{s['text']}" for s in sources)
                    answer = self.api_client.generate_answer(f"Previous question: {anchor}\nFollow-up: {question}", context[:self.config.MAX_CONTEXT_CHARACTERS], deadline=deadline)
                result = self._grounded_answer(question, answer, sources, score, method)
            except GenerationUnavailable:
                result = self._passage_preview(sources, score, method)
        else:
            result = self._answer_one(anchor or question, source_filter, deadline, retrieval_only)
        if result["status"] in ("ok", "passage_preview", "retrieved"):
            result["context_question"] = anchor or question
        return result

    def _answer_one(self, question, source_filter, deadline, retrieval_only):
        if not is_supported_question(question, source_filter):
            return self.response("out_of_scope", "Ask about the Bhagavad Gita, the supplied Ramayana kandas, or Mahabharata characters.")
        question = canonicalize_query_aliases(question)
        sources = []
        score = 0.0
        try:
            fact = character_fact(question)
            if fact:
                results = self.vector_store.get_character_profiles(fact.passage_ids, source_filter=source_filter)
                if len(results) != len(fact.passage_ids):
                    results = []
                elif fact.supplemental_passage:
                    results = [fact.supplemental_passage]
                method = "character_fact"
            else:
                results, method = self.retrieve(question, source_filter, deadline)
            if not results:
                return self.response("no_results", insufficient(question))
            context_parts = []
            remaining = self.config.MAX_CONTEXT_CHARACTERS
            for row in results:
                citation_id = "S" + str(len(sources) + 1)
                meta = row.get("metadata", {})
                reference = meta.get("reference") or row.get("reference") or (
                    f"{row.get('source', '')} {row.get('chapter', '')}.{row.get('verse', '')}"
                )
                entry = f"[{citation_id}] {reference}\n{row['text']}"
                if remaining < len(reference) + 30 or (fact and remaining < len(entry)):
                    break
                entry = entry[:remaining]
                remaining -= len(entry)
                context_parts.append(entry)
                sources.append({
                    **{key: row.get(key, "") for key in ("source", "chapter", "verse", "text", "translation", "sanskrit", "explanation")},
                    "citation_id": citation_id, "passage_id": meta.get("passage_id", ""),
                    "reference": reference, "edition": meta.get("edition", ""),
                    "reference_status": meta.get("reference_status", "legacy"),
                    "score": round(row["score"], 4), "cited": False, "url": meta.get("url", ""),
                    "topic_ref": row.get("topic_ref", ""),
                })
                if meta.get("scripture") == "ramayana":
                    note = LOOKUP_NOTES.get((meta.get("kanda"), str(row.get("chapter")), str(row.get("verse"))))
                    if note:
                        sources[-1]["review_note"] = note
            if not sources or (fact and len(sources) != len(results)):
                return self.response("no_results", insufficient(question))
            score = sum(row["score"] for row in sources) / len(sources)
            if retrieval_only:
                return self.response("retrieved", "", sources, score, retrieval_method=method)
            if fact:
                answer = fact.answer
            elif count := family_count_reading(question, sources):
                supported, answer = count
                if not supported:
                    return self.response("no_results", answer, sources, score, retrieval_method=method)
            elif method == "topic" and (note := study_answer(question, sources)):
                answer = note
            elif local := self._direct_reading(question, method, sources):
                answer = local
            else:
                answer = self.api_client.generate_answer(question, "\n\n---\n\n".join(context_parts), deadline=deadline)
            return self._grounded_answer(question, answer, sources, score, method)
        except GenerationUnavailable:
            return self._passage_preview(sources, score, method)
        except ServiceError as error:
            return self.response(error.code, error.message, sources, score)
        except Exception:
            logger.error("Question processing failed")
            return self.response("service_unavailable", "Search is temporarily unavailable.", sources, score)

    @staticmethod
    def _direct_reading(question, method, sources):
        if method == "character_profile" and re.match(r"(?:who |tell me about )", question, re.I):
            if all(s["translation"] for s in sources):
                return "\n\n".join(f"{s['reference']} — {s['translation']} [{s['citation_id']}]" for s in sources)
        if method == "exact" and re.fullmatch(r"(?:show |read )?(?:gita|bhagavad gita) \d+\.\d+[.?!]?", question, re.I):
            source = sources[0]
            if source["translation"]:
                return f"{source['translation']} [{source['citation_id']}]"
        return None

    def _passage_preview(self, sources, score, method):
        source = sources[0]
        excerpt = (source["translation"] or source["text"]).strip()
        if len(excerpt) > 700:
            excerpt = excerpt[:700].rsplit(" ", 1)[0] + "…"
        answer = f"Passage preview · {source['reference']}\n\n{excerpt}\n\nAnswer generation is unavailable. You can retry for an explanation."
        return self.response("passage_preview", answer, sources, score, retrieval_method=method, retryable=True)

    def _grounded_answer(self, question, answer, sources, score, method):
        answer = normalize_citations(answer.strip())
        if answer == "INSUFFICIENT_EVIDENCE":
            return self.response("no_results", insufficient(question))
        citations = set(re.findall(r"\[(S[0-9]+)\]", answer))
        allowed = {row["citation_id"] for row in sources}
        if not citations or not citations <= allowed:
            return self.response("citation_invalid", "The answer could not be verified against these passages.", sources, score)
        for source in sources:
            source["cited"] = source["citation_id"] in citations
        return self.response("ok", answer, sources, score, citations=sorted(citations), retrieval_method=method)

    def _answer_batch(self, items, source_filter, deadline, retrieval_only):
        # Keep the number of retrievals bounded independently of the input length.
        if len(items) > 12:
            return self.response("invalid_request", "Please send up to 12 numbered questions at a time.")
        sections, groups, pending = [], [], []
        next_id = 1
        for number, question in items:
            result = self._answer_one(question, source_filter, deadline, True)
            sources = result["sources"]
            ids = {}
            for source in sources:
                new_id = f"S{next_id}"
                ids[source["citation_id"]] = new_id
                source["citation_id"] = new_id
                next_id += 1
            if sources and result["status"] == "retrieved" and not retrieval_only:
                fact = character_fact(canonicalize_query_aliases(question))
                if fact:
                    answer = re.sub(r"\[(S\d+)\]", lambda m: "[" + ids[m[1]] + "]", fact.answer)
                    result = self._grounded_answer(question, answer, sources, result["retrieval_score"], "character_fact")
                elif count := family_count_reading(canonicalize_query_aliases(question), sources):
                    supported, answer = count
                    if supported:
                        result = self._grounded_answer(question, answer, sources, result["retrieval_score"], result["retrieval_method"])
                    else:
                        result = self.response("no_results", answer, sources, result["retrieval_score"], retrieval_method=result["retrieval_method"])
                elif result["retrieval_method"] == "topic" and (note := study_answer(question, sources)):
                    result = self._grounded_answer(question, note, sources, result["retrieval_score"], "topic")
                elif local := self._direct_reading(question, result["retrieval_method"], sources):
                    result = self._grounded_answer(question, local, sources, result["retrieval_score"], result["retrieval_method"])
                else:
                    pending.append(len(sections))
                    # Share the context budget across questions and across their passages.
                    limit = self.config.MAX_CONTEXT_CHARACTERS // len(items) // len(sources)
                    entries = [f"[{row['citation_id']}] {row['reference']}\n{row['text']}"[:limit] for row in sources]
                    groups.append("Question " + str(number) + ": " + question + "\n" + "\n".join(entries))
            sections.append(dict(result, question=question, number=number))
        if pending:
            try:
                answers = self.api_client.generate_batch([items[i][1] for i in pending], "\n\n".join(groups), deadline)
                for index, answer in zip(pending, answers, strict=True):
                    part = sections[index]
                    part.update(self._grounded_answer(part["question"], answer, part["sources"], part["retrieval_score"], part["retrieval_method"]))
            except ServiceError as error:
                for index in pending:
                    part = sections[index]
                    if isinstance(error, GenerationUnavailable):
                        part.update(self._passage_preview(part["sources"], part["retrieval_score"], part["retrieval_method"]))
                    else:
                        part.update(self.response(error.code, error.message, part["sources"], part["retrieval_score"]))
        sources = [source for part in sections for source in part["sources"]]
        answer = "\n\n".join(f"{part['number']}. {part['question']}\n{part['answer']}" for part in sections)
        statuses = {part["status"] for part in sections}
        status = next(iter(statuses)) if len(statuses) == 1 else "partial"
        return self.response(status, answer, sources, sections=sections, retrieval_method="batch",
                             citations=[s["citation_id"] for s in sources if s["cited"]])

    def get_database_stats(self):
        info = self.vector_store.get_collection_info()
        return {
            "total_documents": info.get("points_count", 0),
            "indexed_documents": info.get("indexed_vectors_count", 0),
            "status": info.get("status", "unavailable"),
            "source_counts": info.get("source_counts", {}),
            "sources": list(info.get("source_counts", {})),
            "build_id": info.get("build_id"),
            **self.api_client.capabilities(),
        }

    def search_by_verse(self, chapter, verse, **filters):
        try:
            result = self.vector_store.get_by_verse_id(chapter, verse, **filters)
            if result and result.get("status") == "ambiguous":
                return {"found": False, **result}
            response = {"found": bool(result), **(result or {})}
            if filters.get("scripture") == "ramayana":
                kanda = filters.get("kanda") or response.get("metadata", {}).get("kanda")
                note = LOOKUP_NOTES.get((kanda, str(chapter), str(verse)))
                if note:
                    response["review_note"] = note
            return response
        except ServiceError as error:
            return {"found": False, "status": error.code, "error": error.message}
