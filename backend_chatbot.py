"""Command-line access to the same retrieval and answer contract as the web app."""

import argparse
import json
import sys

from services.rag_service import RAGService
from services.sources import SOURCE_MAP


class BackendChatbot:
    def __init__(self, rag_service=None):
        self.rag_service = rag_service or RAGService()

    def initialize_database(self, force_reload=False):
        try:
            manifest = self.rag_service.initialize_database(force_reload=force_reload)
            print(f"Activated {manifest['document_count']} passage chunks.")
            return True
        except Exception as error:
            print(f"Index build failed ({type(error).__name__}). Check configuration and source validation.")
            return False

    def get_database_stats(self):
        stats = self.rag_service.get_database_stats()
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return stats

    def search_by_verse(self, chapter, verse, scripture="gita", kanda=""):
        result = self.rag_service.search_by_verse(chapter, verse, scripture=scripture, kanda=kanda)
        if result.get("found"):
            print(result.get("reference", f"{chapter}.{verse}"))
            for field in ("sanskrit", "translation", "explanation"):
                if result.get(field):
                    print(result[field])
        else:
            print(result.get("error", "Choose a kanda." if result.get("status") == "ambiguous" else "This verse is outside the available coverage."))
        return result

    def answer_question(self, question, source_filter=None, json_output=False, previous_question=None):
        context = {"previous_question": previous_question} if previous_question else {}
        result = self.rag_service.search_and_answer(question, SOURCE_MAP.get(source_filter, source_filter), **context)
        if json_output:
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return result
        for part in result.get("sections", [result]):
            if "question" in part:
                print(f"\n{part['number']}. {part['question']}")
            print(part["display_answer"])
            for source in part["sources"]:
                if part["status"] == "ok" and not source["cited"]:
                    continue
                print(source["reference"])
                print(source.get("text", ""))
        return result

    def interactive_mode(self, source_filter=None):
        previous = None
        print("Ask a scripture question. Commands are stats, verse <chapter> <verse>, reload, and quit.")
        while True:
            try:
                question = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if question.casefold() in ("quit", "exit", "q"):
                break
            if not question:
                continue
            if question == "stats":
                self.get_database_stats()
            elif question == "reload":
                self.initialize_database(force_reload=True)
            elif question.startswith("verse "):
                previous = None
                parts = question.split()
                if len(parts) == 3 and all(part.isdecimal() for part in parts[1:]):
                    self.search_by_verse(parts[1], parts[2])
                else:
                    print("Use verse <chapter> <verse>. The interactive command looks up the Gita.")
            else:
                result = self.answer_question(question.removeprefix("ask "), source_filter, previous_question=previous)
                previous = result.get("context_question")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--force-reload", action="store_true")
    parser.add_argument("--question", "-q")
    parser.add_argument("--verse", nargs=2, metavar=("CHAPTER", "VERSE"))
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--interactive", "-i", action="store_true")
    parser.add_argument("--source", choices=list(SOURCE_MAP))
    parser.add_argument("--scripture", choices=["gita", "ramayana"], default="gita")
    parser.add_argument("--kanda", default="")
    parser.add_argument("--json", action="store_true", dest="json_output")
    args = parser.parse_args()
    chatbot = BackendChatbot()
    try:
        if args.init and not chatbot.initialize_database(args.force_reload):
            return 1
        if args.stats:
            chatbot.get_database_stats()
        elif args.verse:
            from services.sources import normalize_kanda
            try:
                kanda = normalize_kanda(args.kanda) if args.kanda else ""
            except ValueError:
                parser.error("Choose a supported Ramayana kanda")
            result = chatbot.search_by_verse(*args.verse, scripture=args.scripture, kanda=kanda)
            return 0 if result.get("found") else 1
        elif args.question:
            result = chatbot.answer_question(args.question, args.source, args.json_output)
            return 0 if result["status"] in ("ok", "partial", "passage_preview", "out_of_scope", "no_results") else 1
        elif args.interactive or not args.init:
            chatbot.interactive_mode(args.source)
    finally:
        chatbot.rag_service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
