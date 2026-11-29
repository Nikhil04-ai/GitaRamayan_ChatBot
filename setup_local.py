"""Check the local installation and optionally create an environment file."""

import argparse
import importlib.util
import sys
from pathlib import Path

from config import Config
from services.api_client import APIClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create-env", action="store_true", help="Create .env from .env.example when absent")
    parser.add_argument("--download-model", action="store_true", help="Download the pinned public local embedding model")
    args = parser.parse_args()
    if args.create_env:
        path = Config.BASE_DIR / ".env"
        if path.exists():
            print("The existing .env file is already available.")
        else:
            with path.open("x", encoding="utf-8") as target:
                target.write((Config.BASE_DIR / ".env.example").read_text(encoding="utf-8"))
            print("Created .env. Fill in your API credentials and run this check again.")
    if args.download_model and Config.EMBEDDING_PROVIDER == "local":
        from services.local_embeddings import download_model
        download_model()
        print("The local embedding model is available.")
    checks = {"Python 3.11+": sys.version_info >= (3, 11)}
    for module in ("flask", "requests", "numpy", "faiss", "dotenv", "filelock", "huggingface_hub"):
        checks[module] = importlib.util.find_spec(module) is not None
    for source, filename in Config.get_data_files().items():
        checks[source] = (Config.DATA_DIR / filename).is_file()
    if Config.EMBEDDING_PROVIDER == "local":
        for module in ("onnxruntime", "tokenizers"):
            checks[module] = importlib.util.find_spec(module) is not None
        checks["local embedding model"] = all((Config.LOCAL_MODEL_DIR / name).is_file()
                                             for name in (Config.LOCAL_MODEL_FILE, "tokenizer.json"))
    for name, passed in checks.items():
        print(("OK " if passed else "MISSING ") + name)
    for capability, configured in APIClient().capabilities().items():
        print(capability + "=" + str(configured).lower())
    print("Build the corpus with python data_loader.py, then start python main.py.")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
