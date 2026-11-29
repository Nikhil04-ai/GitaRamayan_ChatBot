import logging
import re
import time

from config import Config
from services.api_client import APIClient
from services.errors import ServiceError, IndexUnavailable
from services.faiss_vector_store import FaissVectorStore
from services.scope import canonicalize_query_aliases, is_supported_question
from services.sources import KANDA_NAMES, normalize_name
from utils.text_utils import TextNormalizer, normalize_citations

logger = logging.getLogger(__name__)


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
            "status": status, "answer": answer, "sources": sources,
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
        reference = self._exact_reference(question, source_filter)
        if reference:
            result = self.vector_store.get_by_verse_id(**reference)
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
                   meta.get("edition", row.get("source")))
            if key in seen:
                continue
            seen.add(key)
            selected.append(row)
            if len(selected) == 5:
                break
        return selected, "semantic"

    def search_and_answer(self, question, source_filter=None, deadline=None, retrieval_only=False):
        deadline = deadline or time.monotonic() + self.config.REQUEST_TIMEOUT_SECONDS
        if not is_supported_question(question, source_filter):
            return self.response("out_of_scope", "Ask about the Bhagavad Gita, the supplied Ramayana kandas, or Mahabharata characters.")
        sources = []
        score = 0.0
        try:
            results, method = self.retrieve(question, source_filter, deadline)
            if not results:
                return self.response("no_results", "The available passages do not provide enough information to answer this question.")
            context_parts = []
            remaining = self.config.MAX_CONTEXT_CHARACTERS
            for row in results:
                citation_id = "S" + str(len(sources) + 1)
                meta = row.get("metadata", {})
                reference = meta.get("reference") or row.get("reference") or (
                    f"{row.get('source', '')} {row.get('chapter', '')}.{row.get('verse', '')}"
                )
                entry = f"[{citation_id}] {reference}\n{row['text']}"
                if remaining < len(reference) + 30:
                    break
                entry = entry[:remaining]
                remaining -= len(entry)
                context_parts.append(entry)
                sources.append({
                    **{key: row.get(key, "") for key in ("source", "chapter", "verse", "text", "translation", "sanskrit", "explanation")},
                    "citation_id": citation_id, "passage_id": meta.get("passage_id", ""),
                    "reference": reference, "edition": meta.get("edition", ""),
                    "reference_status": meta.get("reference_status", "legacy"),
                    "score": round(row["score"], 4), "cited": False,
                })
            score = sum(row["score"] for row in sources) / len(sources)
            if retrieval_only:
                return self.response("retrieved", "", sources, score, retrieval_method=method)
            answer = self.api_client.generate_answer(
                canonicalize_query_aliases(question), "\n\n---\n\n".join(context_parts), deadline=deadline
            )
            answer = normalize_citations(answer)
            citations = set(re.findall(r"\[(S[0-9]+)\]", answer))
            allowed = {row["citation_id"] for row in sources}
            if not citations or not citations <= allowed:
                return self.response("citation_invalid", "The generated answer could not be linked reliably to the retrieved passages. Please read the passages below or try again.", sources, score)
            for source in sources:
                source["cited"] = source["citation_id"] in citations
            return self.response("ok", answer, sources, score, citations=sorted(citations), retrieval_method=method)
        except ServiceError as error:
            return self.response(error.code, error.message, sources, score)
        except Exception:
            logger.error("Question processing failed")
            return self.response("service_unavailable", "Search is temporarily unavailable.", sources, score)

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
            return {"found": bool(result), **(result or {})}
        except ServiceError as error:
            return {"found": False, "status": error.code, "error": error.message}
