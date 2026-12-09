**GitaRamayan ChatBot**

**Live demo** [Open DharmaBot](https://dharmabot-nwv7.onrender.com)

Ask questions about the supplied Bhagavad Gita, six Ramayana kandas, and Mahabharata character profiles. The Flask app retrieves passages with FAISS, keeps metadata in SQLite, and generates answers with validated passage citations. The same services power the web interface and CLI.

**Corpus and references**

All original documents are in `attached_assets/`. The six active source files are defined in `services/sources.py`. They contain 700 Gita verses in two complementary datasets, two Ramayana verse collections, 74 Ramayana character profiles, and 249 Mahabharata character profiles. The Ramayana collections cover Bala, Ayodhya, Aranya, Kishkindha, Sundara, and Yuddha kandas.

The processor merges matching Gita translations with their questions and commentary and preserves alternate Ramayana wording and partial or grouped references. The reviewed corpus contains 44,000 chunks and 21,406 canonical passage references. The importer excludes two empty translations and two editorial notes from verse search. The [reference review](evaluation/ramayana_review.md) records the evidence for all 15 originally flagged references. Translator attribution and reuse terms require review.

**Windows quick start**

Install Python 3.11 or newer. Run these commands from the repository folder in PowerShell. Use `py -0p` to list the versions the launcher can use, and replace `-3.11` with your installed version if needed. For a portable installation, run its `python.exe` with `-m venv .venv`.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_local.py --create-env
```

Open `.env` and set `EMBEDDING_PROVIDER=local` for CPU embeddings. Configure at least one answer provider. The answer selection order is Groq, Gemini, then OpenRouter. Existing environment variables take precedence over values in the file. The setup command preserves an existing environment file.

```powershell
.\.venv\Scripts\python.exe setup_local.py --download-model
.\.venv\Scripts\python.exe data_loader.py
.\.venv\Scripts\python.exe main.py
```

Open http://127.0.0.1:5000. Local mode downloads a pinned public multilingual-e5-small model and tokenizer into the ignored models directory. The 118 MB quantized ONNX model runs on CPU in batches of eight. The first build of 44,018 chunks took about 53 minutes on the Windows test machine. Completed build batches are cached under indexes so an interrupted build can reuse them. A missing model, failed batch, or invalid source stops activation. A valid previous build stays available.

On macOS or Linux, create the environment with `python3 -m venv .venv`, activate it, then run the same Python commands. The `pyproject.toml` dependencies come from `requirements.txt`. Development and deployment run from the repository root.

**Configuration**

| Setting | Purpose |
| --- | --- |
| EMBEDDING_PROVIDER | Set local for multilingual-e5-small, gemini for gemini-embedding-001, or mistral for mistral-embed. Existing configurations default to mistral when this setting is absent |
| MISTRAL_API_KEY | Embedding key when EMBEDDING_PROVIDER=mistral |
| GROQ_API_KEY | First answer provider when configured |
| GEMINI_API_KEY | Embedding key when EMBEDDING_PROVIDER=gemini, also an answer provider |
| OPENROUTER_API_KEY | Next answer provider when configured |
| GROQ_MODEL / GEMINI_MODEL | Override the configured answer model |
| INDEX_DIR | Optional absolute directory for index releases, defaults to indexes under the repo |
| HF_REPO_ID | Hugging Face dataset repository used for index releases |
| HF_INDEX_REVISION | Full 40-character commit SHA printed by the upload command |
| HF_TOKEN | Write access for upload, read access for a private download |
| MAX_QUESTION_LENGTH | Maximum question length, defaults to 2000 characters |
| REQUEST_TIMEOUT_SECONDS | Shared provider deadline, defaults to 35 seconds |
| SEARCH_RATE_LIMIT | Searches per client per minute per worker, defaults to 20, use 0 to disable |
| TRUST_PROXY | Trust one reverse proxy's forwarded headers when explicitly enabled |
| SIMILARITY_THRESHOLD | Retrieval cutoff, defaults to 0.65 and needs benchmark calibration |
| PORT | Local server port, defaults to 5000 |

Exact verse lookup uses local metadata independently of the embedding service. Answer generation requires a configured provider. The ready endpoint reports the validated index separately from configured provider capabilities.

Local embeddings use 384 dimensions, passage and query prefixes, masked mean pooling, and L2 normalization. Gemini and Mistral use 1024 dimensions with L2 normalization. Gemini uses RETRIEVAL_DOCUMENT for corpus passages and RETRIEVAL_QUERY for search questions. Set EMBEDDING_PROVIDER=gemini with GEMINI_API_KEY to use the available Gemini API quota. Gemini responses supply retry delays when throttled. Changing providers requires a new index build. Provider, model, and local model revision validation reject an incompatible release.

**Index maintenance and rollback**

Every build has its own directory containing `vector_index.faiss`, `metadata.db`, and `manifest.json`. The manifest records embedding configuration, raw-source checksums, source coverage, anomaly reports, and artifact checksums. Activation replaces one pointer after validation. Serving opens SQLite read-only and refreshes readers when the pointer changes.

```powershell
.\.venv\Scripts\python.exe data_loader.py --force
.\.venv\Scripts\python.exe data_loader.py --rollback
```

Failed staging directories can be inspected without changing the active release. The build lock is released when the process exits. Keep previous release directories available while readers use them.

For a legacy root-level FAISS and SQLite pair, confirm which embedding model created it and import it explicitly.

```powershell
.\.venv\Scripts\python.exe data_loader.py --adopt-legacy --embedding-model mistral-embed
```

Import verifies dimensions, IDs, and metadata integrity. The model argument records the operator's attestation. Old hash-embedding builds require a rebuild with real embeddings.

**Publishing and deployment**

`upload_index.py` publishes all three artifacts in one Hugging Face dataset commit. Sign in with `hf auth login` or provide a write-enabled `HF_TOKEN` locally. The upload command prints the immutable revision for deployment.

```powershell
.\.venv\Scripts\python.exe upload_index.py your-account/your-index --private
```

Set `HF_REPO_ID` and `HF_INDEX_REVISION` on the Render service and configure the answer provider keys. Set `EMBEDDING_PROVIDER` to the provider recorded in the published index. For a private dataset, set the service's `HF_TOKEN` to a read token scoped to that dataset. The included `render.yaml` downloads the local model during its build, downloads the pinned index release at startup, validates it, and runs one Gunicorn worker with four threads. Its health check uses `/api/ready`. Enable trusted proxy handling only for the intended reverse proxy topology.

A warm start verifies the selected release. A different revision downloads into a staging directory before activation. Required RAM, response latency, and traffic capacity need measurements on the chosen instance. Additional workers have independent rate-limit counters.

**CLI and API**

```powershell
.\.venv\Scripts\python.exe backend_chatbot.py --stats
.\.venv\Scripts\python.exe backend_chatbot.py -q "Explain Gita 2.47" --source gita
.\.venv\Scripts\python.exe backend_chatbot.py --verse 1 1 --scripture ramayana --kanda ayodhya
.\.venv\Scripts\python.exe backend_chatbot.py -q "Who is Hanuman?" --source ramayana --json
```

| Endpoint | Behavior |
| --- | --- |
| POST /api/search | JSON question and optional source_filter, returns status, answer, sources, and retrieval_score |
| GET /api/verse/2/47 | Legacy two-field lookup defaults to the Bhagavad Gita |
| GET /api/verse/1/1?scripture=ramayana&kanda=bala | Ramayana lookup with full identity |
| GET /api/stats | Counts and configured service capabilities |
| GET /api/ready | HTTP 200 for a validated index, HTTP 503 when unavailable |
| GET /api/sources | Source definitions and supported kandas |

The API uses explicit unavailable states for provider and index failures. It retains `confidence` as a compatibility field for retrieval similarity. Human review determines factual support and interpretation quality.

**Verification and evaluation**

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
node tests/test_frontend.cjs
.\.venv\Scripts\python.exe evaluate.py --corpus-only --output evaluation/corpus_report.json
.\.venv\Scripts\python.exe evaluate.py --retrieval-only --output evaluation/retrieval_baseline.json
.\.venv\Scripts\python.exe evaluate.py --output evaluation/latest_answers.json
.\.venv\Scripts\python.exe evaluate.py --cases evaluation/conversations.json --output evaluation/latest_conversations.json
```

The benchmark covers English, Hindi, Hinglish, aliases, exact references, source filters, unsupported questions, and ambiguous lookups. Reports include retrieval hits at five, expected statuses, returned-answer rate, citation ID validity, language and scripture breakdowns, latency, index artifact sizes, and a manual answer-support field. Expected-term matching is a diagnostic. Review the cited passages to judge whether each claim is supported. Rerunning evaluation replaces the report and resets manual review fields.

A report with mode `blocked` identifies missing live prerequisites and leaves accuracy fields empty. The corpus audit runs without provider calls. CI runs regression tests and the corpus audit on Python 3.11 and 3.13.

The [reviewed 21-case run](evaluation/answers_21_reviewed.json) preserves the pre-correction index ID and its returned passages. All 15 answerable questions received answers with valid citation IDs. Review against those passages rated 12 fully supported and three partially supported. The three family-count checks passed. The earlier 18-case report recorded 13 answers on 14 answerable questions. The workplace-duty question in the 21-case run missed the expected Gita 2.47 reference.

The [conversation results](evaluation/conversation_results.json) use the context returned by each preceding turn. They cover the reason for Bhishma's vow in Hindi and Hinglish, a switch to Pandu, and a pronoun referring back to Pandu. Follow-ups check the returned status, cited passage, and expected answer terms.

The improvement work and remaining live checks are tracked in [plan.md](plan.md). Qdrant's older standalone module is retained for reference and has an optional dependency group.
