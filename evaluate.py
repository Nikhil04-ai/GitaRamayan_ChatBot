"""Evaluate retrieval and citations, or audit corpus coverage without API calls."""

import argparse
import json
import re
import time
from pathlib import Path

from config import Config
from services.api_client import APIClient
from services.document_processor import DocumentProcessor
from services.index_manager import ARTIFACTS
from services.rag_service import RAGService
from services.sources import SOURCE_MAP, normalize_name


def corpus_report(cases):
    processor = DocumentProcessor()
    documents = processor.process_all_files()
    references = {doc["metadata"]["passage_id"] for doc in documents}
    expected = {ref for case in cases for ref in case.get("expected_passages", [])}
    return {
        "mode": "corpus_audit", "document_chunks": len(documents),
        "canonical_passages": len(references),
        "missing_benchmark_passages": sorted(expected - references),
        "sources": processor.source_manifest,
    }


def evaluate(service, cases, retrieval_only=False):
    records = []
    contexts = {}
    for case in cases:
        started = time.monotonic()
        parent = case.get("follows")
        context = {"previous_question": contexts[parent]} if parent else {}
        result = service.search_and_answer(
            case["question"], SOURCE_MAP.get(case.get("source_filter")), retrieval_only=retrieval_only, **context
        )
        contexts[case["id"]] = result.get("context_question")
        sources = result.get("sources", [])
        retrieved = {source.get("passage_id") for source in sources[:5]}
        expected = set(case.get("expected_passages", []))
        scripture = "+".join(sorted({reference.split(":")[0] for reference in expected})) or "scope"
        citations = set(result.get("citations", []))
        allowed = {source.get("citation_id") for source in sources}
        answer = normalize_name(result.get("answer", ""))
        count_support = None
        check = case.get("count_check")
        if check and not retrieval_only:
            if check["disposition"] == "unknown":
                count_support = (result["status"] == "no_results" and bool(expected & retrieved)
                                 and bool(re.search(r"do not establish the total|kul sankhya tay nahi", answer)))
            else:
                cited_passages = {s.get("passage_id") for s in sources if s.get("citation_id") in citations}
                count_support = (result["status"] == "ok" and expected <= cited_passages and
                                 bool(re.search(check["claim"], answer, re.I)))
        records.append({
            "id": case["id"], "language": case["language"], "scripture": scripture, "status": result["status"],
            "retrieval_hit_at_5": bool(expected & retrieved) if expected else None,
            "expected_status_match": result["status"] == case["expected_status"] if "expected_status" in case else None,
            "citation_ids_valid": bool(citations) and citations <= allowed if result["status"] == "ok" else None,
            "expected_terms_present": all(normalize_name(term) in answer for term in case["expected_terms"])
                                      if case.get("expected_terms") and not retrieval_only else None,
            "answer_support_review": None,
            "family_count_supported": count_support,
            "seconds": round(time.monotonic() - started, 3),
            "answer": result.get("answer", ""), "sources": sources,
        })
        if parent:
            record = records[-1]
            record.update(follows=parent, previous_question=context["previous_question"])
            if not retrieval_only:
                cited = {s["passage_id"] for s in sources if s["citation_id"] in citations}
                record["followup_passed"] = bool(context["previous_question"]) and (
                    record["expected_status_match"] is True and expected <= cited
                    and record["expected_terms_present"] is not False
                )
    retrieval = [record["retrieval_hit_at_5"] for record in records if record["retrieval_hit_at_5"] is not None]
    statuses = [record["expected_status_match"] for record in records if record["expected_status_match"] is not None]
    citations = [record["citation_ids_valid"] for record in records if record["citation_ids_valid"] is not None]
    answerable = [record for record, case in zip(records, cases) if record["retrieval_hit_at_5"] is not None
                  and case.get("expected_status", "ok") == "ok"]
    counts = [r["family_count_supported"] for r in records if r["family_count_supported"] is not None]
    answered = [record for record in answerable if record["status"] == "ok"]
    seconds = sorted(record["seconds"] for record in records)
    return {
        "mode": "retrieval" if retrieval_only else "answers",
        "case_count": len(records),
        "retrieval_hit_rate_at_5": sum(retrieval) / len(retrieval) if retrieval else None,
        "expected_status_rate": sum(statuses) / len(statuses) if statuses else None,
        "citation_id_validity": sum(citations) / len(citations) if citations else None,
        "answerable_case_count": len(answerable),
        "answers_returned": len(answered) if not retrieval_only else None,
        "answer_success_rate": len(answered) / len(answerable) if answerable and not retrieval_only else None,
        "answer_support": None,
        "family_count_support_rate": sum(counts) / len(counts) if counts else None,
        "review_instruction": "Review each factual claim against its cited passage and record answer_support_review.",
        "latency_p50_seconds": seconds[len(seconds) // 2] if seconds else None,
        "latency_p95_seconds": seconds[min(len(seconds)-1, int(len(seconds)*0.95))] if seconds else None,
        "by_language": {
            language: {"cases": len([r for r in records if r["language"] == language]),
                       "retrieval_hits": sum(r["retrieval_hit_at_5"] is True for r in records if r["language"] == language)}
            for language in sorted({record["language"] for record in records})
        },
        "by_scripture": {
            scripture: {"cases": len([r for r in records if r["scripture"] == scripture]),
                        "retrieval_hits": sum(r["retrieval_hit_at_5"] is True for r in records if r["scripture"] == scripture)}
            for scripture in sorted({record["scripture"] for record in records})
        },
        "results": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=Config.BASE_DIR / "evaluation" / "cases.json")
    parser.add_argument("--output", type=Path, default=Config.BASE_DIR / "evaluation" / "baseline.json")
    parser.add_argument("--corpus-only", action="store_true")
    parser.add_argument("--retrieval-only", action="store_true")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    exit_code = 0
    if args.corpus_only:
        report = corpus_report(cases)
        if report["missing_benchmark_passages"]:
            exit_code = 1
    else:
        service = RAGService()
        try:
            stats = service.get_database_stats()
            if stats["status"] != "available" or not stats["embeddings_configured"]:
                report = {"mode": "blocked", "prerequisites": stats,
                          "retrieval_hit_rate_at_5": None, "answer_support": None,
                          "required_action": "Configure the selected embedding provider and build or download a validated index release."}
                exit_code = 2
            else:
                report = evaluate(service, cases, args.retrieval_only)
                if any(row["family_count_supported"] is False or row.get("followup_passed") is False
                       or (not args.retrieval_only and row["expected_status_match"] is False)
                       for row in report["results"]):
                    exit_code = 1
                report["index"] = stats
                directory = Config.INDEX_DIR / stats["build_id"]
                report["index_artifacts_bytes"] = {name: (directory / name).stat().st_size for name in ARTIFACTS}
                report["embedding_config"] = {
                    "provider": Config.EMBEDDING_PROVIDER, "model": Config.EMBEDDING_MODEL,
                    "dimension": Config.EMBEDDING_DIMENSION,
                }
        finally:
            service.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Saved evaluation report to " + str(args.output))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
