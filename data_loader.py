"""Build, inspect, import, or roll back a complete index release."""

import argparse
import json
import logging
from pathlib import Path

from services.index_manager import adopt_legacy, build_index, rollback


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Build and activate a replacement index")
    parser.add_argument("--rollback", action="store_true", help="Activate the previous validated release")
    parser.add_argument("--adopt-legacy", action="store_true", help="Import legacy root-level FAISS and SQLite files")
    parser.add_argument("--embedding-model", help="Embedding model used to create the legacy index")
    args = parser.parse_args()
    try:
        if args.rollback:
            manifest = rollback()
        elif args.adopt_legacy:
            if not args.embedding_model:
                parser.error("--adopt-legacy requires --embedding-model")
            manifest = adopt_legacy(Path("vector_index.faiss"), Path("metadata.db"), args.embedding_model)
        else:
            manifest = build_index(force_reload=args.force)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    except Exception as error:
        parser.exit(1, f"Index operation failed ({type(error).__name__}). The previous release remains active.\n")


if __name__ == "__main__":
    main()
