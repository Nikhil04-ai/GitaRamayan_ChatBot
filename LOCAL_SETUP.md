**Local setup**

Use the Windows quick start in [README.md](README.md). It covers Python 3.11+, a workspace virtual environment, API keys, index creation, the web app, CLI commands, and rollback.

The source documents are in `attached_assets/`. Build artifacts are versioned under `indexes/`. Create an environment file with `python setup_local.py --create-env`. The generated file selects local CPU embeddings. Configure an answer provider and download the pinned local model as described in the quick start.

Use `python setup_local.py` to verify imports, required source files, and configured provider capabilities. The verifier preserves existing configuration.
