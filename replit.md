**Replit operation**

The application serves Flask through `main:app`. The serving path uses validated FAISS and SQLite releases. Source processing and rebuilding run through `data_loader.py`.

Install `requirements.txt`, configure Mistral and an answer provider, and build the index or download a pinned release with `download_index.py` before serving. The source and release configuration is described in [README.md](README.md).

Use `/api/ready` to verify index readiness. Set `HF_REPO_ID` and `HF_INDEX_REVISION` to download a published build. Set trusted proxy handling according to the hosting topology. Provider credentials stay in environment variables.
