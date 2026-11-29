**GitaRamayan ChatBot improvement plan**

Verified against local commit `af76558` during the review on 26-27 November 2026.

The highest priorities are protecting the active index, rendering answers safely, and making scripture references reliable. The application already has Flask routes, FAISS retrieval, SQLite metadata, provider fallbacks, and source cards. The proposed work builds on these components.

**Implementation progress on 29 November 2026**

The code changes are implemented across all five stages. Local verification used Python 3.13.9 in the workspace environment. The suite passed 91 backend regression tests, JavaScript syntax checks, and the frontend HTML-escaping checks. The corpus audit verified that all benchmark passage IDs exist. The activation stress check passed 600 concurrent reads across 40 pointer swaps. The production index now contains 44,018 validated chunks and is active locally.

| Stage | Current result |
| --- | --- |
| 1 | Implemented and covered by request, provider, rendering, and CLI tests |
| 2 | Implemented and covered by failed-build, corruption, ID alignment, atomic transfer, rollback, and concurrent-reader tests |
| 3 | Canonical references, variant preservation, chunking, filtering, and corpus reporting are implemented. The complete local-model index passed validation and activation |
| 4 | English, Hindi, and Hinglish retrieval and live answers were evaluated. Initial and final reports include observed failures, source-support review, language and scripture breakdowns, latency, and artifact sizes |
| 5 | Setup, CLI, documentation, and accessible controls are implemented. Hosted CI passed on fresh Linux runners with Python 3.11 and 3.13. Local Chrome browser checks passed at desktop and emulated mobile widths. A fresh Windows setup passed on Python 3.11.18. Pinned-release deployment remains pending |

The current audit produces 44,018 chunks and 21,430 canonical passage IDs. The two records with blank translations are reported and excluded from chunks. Fifteen unusual references are preserved and flagged for review. All six original source files are retained.

Live answer results are recorded in [evaluation/baseline.json](evaluation/baseline.json), with retrieval results in [evaluation/retrieval_baseline.json](evaluation/retrieval_baseline.json). The initial local reports are preserved in [evaluation/baseline_initial_local.json](evaluation/baseline_initial_local.json) and [evaluation/retrieval_initial_local.json](evaluation/retrieval_initial_local.json). These runs use the same built index. The later run includes fixes for terminal punctuation in exact references, canonical character aliases, citation bracket normalization, language instructions, labeled translation and commentary, and citation-aware provider fallback.

**Free embedding setup and live verification on 29 November 2026**

Initial provider checks found a Mistral HTTP 402 billing restriction, an OpenRouter HTTP 401, and unavailable configured answer models. The current configuration uses `EMBEDDING_PROVIDER=local` with the pinned, quantized `intfloat/multilingual-e5-small` CPU model and 384-dimensional vectors. Groq uses the verified `openai/gpt-oss-120b` model, with verified `gemini-3.1-flash-lite` answer fallback. Gemini embeddings also passed a real API test with 1024 dimensions, then encountered the free-tier limit of 100 embedding requests per minute. The user delegated the final provider choice, and local embeddings were selected for the full build. Completed batches are cached so interrupted maintenance builds can reuse them. Local embedding generation incurs no embedding API fee.

All 44,018 chunks passed vector, metadata ID, source-count, and checksum validation before activation. The release artifacts total 116.75 MiB. The readiness route, scripture and kanda verse routes, a live web search, and the normal CLI entry point were checked successfully.

| Measurement | Initial local run | Final local run |
| --- | --- | --- |
| Expected passage found in the top five | 10 of 14 cases | 13 of 14 cases |
| Expected unsupported, missing, and ambiguous statuses | 2 of 4 cases | 4 of 4 cases |
| Answers returned for answerable cases | 4 of 14 cases | 13 of 14 cases |
| Valid citation IDs among returned answers | 4 of 4 answers | 13 of 13 answers |
| Manually reviewed source support | Pending | 12 fully supported and 1 partially supported answer |

The final run recorded 6.054 seconds at p50 and 30.437 seconds at p95. Provider responses vary between runs. The final report retains one temporary generation failure for `gita-hinglish`; retrying that question through the CLI succeeded. The `krishna-work` question retrieved related commentary from Gita 18.45 and 16.15, while the benchmark expects Gita 2.47. The `rama-hindi` answer added Ayodhya as Dasharatha's location, which is absent from its cited Rama profile. That answer is marked partially supported. These measurements cover the supplied 18-case benchmark.

Local browser verification used Playwright with headless Chrome at 1280 × 900 and an emulated 390 × 667 mobile viewport. The live answer to “Explain Gita 2.47” rendered a citation that opened and focused the matching source card. The verse dialog opened by keyboard, kept Tab focus inside, and restored focus on Escape. Testing exposed and verified fixes for mobile sidebar focus on open and after a filter selection, and keyboard scrolling of long verse text. Closing the sidebar by Escape, its close button, and tapping the backdrop passed. Long verse text scrolled inside the dialog without horizontal page overflow. Both desktop and mobile screenshots were reviewed. The mobile checks used browser emulation.

The Windows quick start passed in a fresh copy of the tracked files using a temporary Python 3.11.18 installation and a new virtual environment. Dependency verification, all 91 backend tests, and frontend checks passed. The setup command generated `.env` and downloaded the pinned model. The build generated all embeddings from an empty index directory, validated and activated 44,018 chunks, and took about 53 minutes. `/api/ready` reported the new release ready. Both headless Chrome and the CLI returned live answers citing Bhagavad Gita 2.47. [Windows quick start](README.md)

The implementation and CI fix are published on `main`. The first hosted run exposed a test configuration defect. Pytest used `.pytest_cache/tmp` as its temporary directory, whose parent was absent in a fresh checkout. The same 21 setup errors were reproduced locally from a copy containing only tracked files. The configuration now uses the repository-root `.pytest_tmp` directory, which is ignored by Git. All 91 tests, the corpus audit, and frontend checks then passed from another fresh copy.

The [hosted verification run](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/actions/runs/46252891694) for commit `97eeeab` passed both Python 3.11 and 3.13 jobs, including dependency installation, backend tests, corpus audit, JavaScript syntax, and frontend regression checks. The workflow is configured in [.github/workflows/checks.yml](.github/workflows/checks.yml). Index publication and pinned-release deployment remain pending.

A local deployment rehearsal copied the three validated production artifacts into an empty directory through the pinned-download path. All three matched the release checksums, and `/api/ready` returned HTTP 200 with 44,018 chunks. The rehearsal used a simulated Hugging Face transfer. The uploader supports cached login and checks that the target is private when passed `--private`. The local suite passed 92 backend tests and the frontend checks.

The findings below describe the original audited commit. Their source links point to that historical code.

**Verification completed**

The review traced the web and CLI entry points through retrieval, answer generation, ingestion, persistence, and deployment. Node.js checks parsed every bundled JSON and CSV, compared overlapping datasets, executed the existing answer formatter and source-card builder, and checked JavaScript syntax. The keyword gate and chunk-boundary examples below were traced from their Python conditions using small JavaScript reproductions.

During the original review, the Python launcher reported no installed runtime and the checkout lacked a local environment file and index artifacts. Implementation subsequently used the existing Anaconda Python runtime through a workspace environment. The live results above verify the local index and configured provider paths. Deployed access controls, interactive layout, production capacity, and broader answer quality require further verification.

**Confirmed findings and their impact**

1. **The web app exposes a destructive rebuild operation.** `POST /api/initialize` has no application authentication and accepts `force_reload`. A forced reload clears the active FAISS index and SQLite rows before reading documents or generating embeddings. Missing data or an API failure can leave search empty. The route can also return a success message after ingestion produces zero documents. The actual deployment's external access controls are unknown. Evidence appears in [routes/main.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/routes/main.py#L84) and [services/rag_service.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/rag_service.py#L32).

   Plan a maintenance command that builds a replacement in a separate version directory, validates it, and activates it only after success. Make web serving read-only with respect to index rebuilding. This is the recommended operating approach for the existing prebuilt-index deployment.

2. **Index and metadata persistence can diverge.** `add_documents()` changes FAISS before inserting SQLite rows. `_save_index()` catches write failures without propagating them. Index loading accepts any readable FAISS file and silently replaces an unreadable file with an empty index. Collection status reports `available` without verifying row/vector alignment. Upload sends the two artifacts in separate commits, while download reads the moving default revision and skips files based on existence. These paths allow stale or mismatched pairs. Evidence appears in [services/faiss_vector_store.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/faiss_vector_store.py#L60), [upload_index.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/upload_index.py#L65), and [download_index.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/download_index.py#L15).

   Add a build manifest containing model, dimension, normalization, corpus revision, schema version, counts, and checksums. Publish a complete build together and download every artifact from one immutable revision. Verify IDs as well as counts, reject incomplete pairs, propagate write errors, and keep the previous valid build available for rollback. Initialize serving resources within each worker and close database connections explicitly when revisiting startup and shutdown.

3. **Embedding failures can silently invalidate retrieval.** Missing Mistral credentials and exhausted retries produce repeated MD5-derived values with the same vector dimension as real embeddings. A failed batch can therefore mix incompatible vectors into one build. Query embedding can also fall back to these values against a real index. Shape compatibility masks the semantic mismatch. Evidence appears in [services/api_client.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/api_client.py#L32).

   Fail an index build on missing, partial, invalid, or failed embeddings. Return an explicit search-unavailable state when query embedding fails. Validate batch size, input/output ordering, dimension, finite values, and nonzero norms. Exact metadata lookup can continue independently of the embedding service.

4. **Generated HTML reaches the answer container without escaping.** Executing the actual `formatAnswer()` with `<img src=x onerror="alert(1)">` returned `<p><img src=x onerror="alert(1)"></p>`. `appendBotMsg()` inserts that output using `innerHTML`. This confirms an unsafe rendering path. Browser script execution and an end-to-end injection through an LLM were outside this verification. Source snippets and user messages already use escaping. Evidence appears in [static/js/app.js](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/static/js/app.js#L32) and [static/js/app.js](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/static/js/app.js#L119).

   Escape answer text before applying the existing limited bold, italic, and paragraph formatting. If richer Markdown is introduced later, sanitize rendered HTML with an explicit allowlist. Add a browser regression check using HTML tags and event-handler attributes.

5. **Verse lookup lacks the fields needed to identify a scripture passage.** The route accepts only chapter and verse. SQLite returns the first matching row with `LIMIT 1`, without scripture, kanda, edition, or chunk selection. In the active Ramayana verse JSON, chapter 1 verse 1 occurs in Bala, Ayodhya, Aranya, Kishkindha, and Yuddha kandas. Gita 1.1 also exists in both Gita datasets. The sources response drops the nested book metadata, and executing the existing source-card builder confirmed that it omits a supplied kanda name. Evidence appears in [routes/main.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/routes/main.py#L58), [services/faiss_vector_store.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/faiss_vector_store.py#L207), and [services/rag_service.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/rag_service.py#L128).

   Introduce canonical scripture and passage IDs, preserving edition and commentary as separate attributes. Use scripture/chapter/verse for the Gita and scripture/kanda/sarga/shloka for the Ramayana. Return full references in answers and source cards. Define a documented Gita default for the legacy two-field endpoint and return ambiguity explicitly wherever a unique passage cannot be selected.

6. **The Gita UI filter excludes the commentary dataset.** The template submits `bhagavad_gita_qa`, which the route maps only to that source. `processed_gita` contains the explanations, and the route already supports a broad `gita` filter covering both sources. The incomplete selection is confirmed by following the submitted value through the mapping. Evidence appears in [templates/index.html](templates/index.html#L33) and [routes/main.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/routes/main.py#L35).

   Make the UI use the broad scripture filters. Keep direct dataset keys available for callers that intentionally select one dataset. Centralize the source definitions used by ingestion, API validation, labels, and filtering.

7. **Source filtering can miss valid matches beyond the global candidate window.** FAISS first retrieves at most `limit * 3` global hits, then applies the requested source filter. With the service's limit of 20, a requested-source passage ranked 61st globally is never considered, even if it is the best passage within that source. The algorithmic limitation is confirmed. Its impact on the current corpus needs measurement. Evidence appears in [services/faiss_vector_store.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/faiss_vector_store.py#L161).

   Add a regression fixture for this case. Select a simple strategy that searches eligible IDs or progressively expands candidates until the requested source has been adequately searched. Measure correctness and latency before choosing the implementation.

8. **Chunking uses characters and sometimes emits a redundant final overlap.** Configuration and documentation describe 400 tokens, while `TextChunker` uses Python string lengths and slices. It continues after emitting a chunk that reaches the end of the input. Tracing the current conditions for 400 plain characters gives chunk lengths `[400, 100]`. For 700 plain characters it gives `[400, 400, 100]`, with the final 100 characters already covered. Evidence appears in [utils/text_utils.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/utils/text_utils.py#L9) and [config.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/config.py#L19).

   Stop after the final covered chunk and validate chunk-size/overlap settings. Preserve complete verses where practical and split long commentary at suitable boundaries. Choose and document the actual length unit, then measure chunk count and retrieval quality before rebuilding the corpus. Run these boundary cases against the Python implementation once the runtime is available.

9. **Data overlap needs a controlled normalization policy.** Both Gita CSVs have 700 rows and all 700 translations match exactly. One Sanskrit field differs, and the files add different question/commentary fields. The active Ramayana files share 15,841 normalized kanda/chapter/verse keys. They contain 18,173 and 18,407 rows, but only 18,023 and 18,234 unique keys respectively under that normalization. Repeated keys need inspection because they can represent variants or numbering issues. Seven bundled Ramayana TXT/JSON pairs match after normalizing line endings and trimming outer whitespace. Those pairs are currently outside the configured sources. Evidence appears in [config.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/config.py#L33) and the files under [attached_assets](attached_assets).

   Record a source manifest, canonical references, raw-file checksums, edition/translator information, and explicit coverage. Merge repeated shared fields while preserving questions, commentary, alternate wording, and original records. Review repeated references before merging their contents. The inactive `verses-extracted` CSV also has 351 rows with four fields under a five-column header, which needs an explicit missing-value policy if that file is enabled.

10. **The prompt and evaluation scripts cannot substantiate answer accuracy.** The prompt explicitly instructs the model to omit citations. The API returns retrieved sources separately, but they are not tied to individual claims. `confidence` averages retrieval scores. The web labels it Relevance, while the CLI labels it Confidence. `train_comprehensive_model.py` rebuilds the index and prints six answer previews without expected answers or scoring. Its 90–95% target has no measured result. `data_loader.py` calls any nonempty answer a successful search, including failure messages. Evidence appears in [services/api_client.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/api_client.py#L129), [services/rag_service.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/rag_service.py#L124), [train_comprehensive_model.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/train_comprehensive_model.py#L24), and [data_loader.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/data_loader.py#L43).

   Establish a benchmark and baseline. Require answers to use the supplied passages, cite server-issued passage IDs, and state when the evidence is insufficient. Validate citation IDs before returning them. Label retrieval similarity consistently and measure factual support separately. Review the bundled 80-row `RamayanaFinal` true/false dataset as candidate evaluation material, checking its references and keeping test statements outside the retrieval corpus.

11. **Request handling and provider failures need consistent boundaries.** Search assumes a JSON object and a string question. Null, array, or numeric inputs can reach the generic 500 handler. Filters have no allowlist validation, question/body size has no application limit, and search has no application rate limit. The OpenRouter call has no explicit timeout, the embedding path can retry repeatedly, and browser fetches have no cancellation deadline. RAG error responses include raw exception strings. Gemini embeds its key in the URL, and caught request exceptions can include that URL. Evidence appears in [routes/main.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/routes/main.py#L22), [services/api_client.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/api_client.py#L220), and [static/js/app.js](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/static/js/app.js#L169).

   Validate inputs before service calls, return suitable 4xx responses, bound outbound calls and the overall request, and sanitize error details. Add a configurable search rate limit for public deployment. Return explicit states for unavailable embeddings, unavailable generation, empty retrieval, and invalid requests. Make the browser handle HTTP status and retry/cancellation states. Test log redaction using synthetic credentials.

12. **The keyword gate rejects valid questions and accepts unrelated ones.** Reproducing the source conditions accepts `What is a sandwich?` through the `what is` pattern. It rejects `What does Krishna teach about duty at a company?` because `company` overrides the Hindu keywords. The patterns use substring checks, including very short strings. Hindi text in Devanagari lacks corresponding keyword coverage. Evidence appears in [services/rag_service.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/services/rag_service.py#L196).

   Replace broad substring allow/deny rules with a measured scope policy that considers explicit scripture references, aliases, selected scripture, and retrieved evidence. Include modern-life applications of scripture, unrelated questions, Hindi, and Hinglish in evaluation. Measure multilingual retrieval independently from accepting a question.

13. **Setup, CLI, and displayed capabilities disagree with the serving code.** The CLI expects `context`, while the service returns `sources`, and it requires OpenRouter in its setup warning even when Groq or Gemini can generate answers. `setup_local.py` checks `faiss_cpu` instead of the installed module name `faiss`, advertises Python 3.8 while the project requires 3.11, and unconditionally overwrites `.env.example`. The dependency lists differ. The old downloader fetches `metadata.json`, while the store reads `metadata.db`. README sections describe Qdrant, and the interface hard-codes Mixtral although provider selection begins with Groq. Evidence appears in [backend_chatbot.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/backend_chatbot.py#L37), [setup_local.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/setup_local.py#L20), [download_assets.py](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/download_assets.py#L5), [pyproject.toml](pyproject.toml), and [README.md](README.md).

   Align both entry points with one response contract and the actual configuration. Fix setup checks and make environment-template generation explicit. Consolidate the supported download path and installation instructions. The configured Mahabharata data contains 249 character profiles and Ramayana character data contains 74. Both active Ramayana verse datasets cover six kandas. Yoga Sutras has no configured source despite prompt claims. Reflect that coverage in the interface and documentation. Record provenance before making claims about translation rights.

14. **Keyboard and small-screen behavior need targeted repair and browser verification.** Suggested questions are clickable list items without keyboard handlers. The verse dialog lacks dialog semantics and focus management. The mobile sidebar is fixed and initially open, while the sidebar and body hide overflow. Long verse content has no modal height/scroll limit. These are confirmed markup/style gaps, and the exact visual impact needs browser testing. Evidence appears in [templates/index.html](templates/index.html#L65), [static/js/app.js](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/static/js/app.js#L326), and [static/css/style.css](https://github.com/Nikhil04-ai/GitaRamayan_ChatBot/blob/af76558c71e30153a09beea7760e11169741666a/static/css/style.css#L920).

   Use buttons for suggested questions, accessible labels for inputs and icon controls, live status announcements, and focus handling for the dialog. Test sidebar access, long references, long commentary, and the on-screen keyboard on narrow viewports. Show full source references and clear error states during this work.

**Implementation sequence**

Complete each stage's checks before publishing its changes. Priorities reflect correctness, data loss, and user impact found in this review. Runtime targets should be set from the first measured baseline.

**Stage 1 — Protect serving and correct failure handling**

- [x] Escape answer output and add an HTML-injection regression check.
- [x] Move public rebuilding to a maintenance command and remove the public initialization control.
- [x] Reject hash fallbacks in semantic builds and searches, validate embeddings, and preserve exact lookup during provider outages.
- [x] Add JSON/type/filter/length validation, sanitized errors, outbound timeouts, an overall request deadline, and a configurable public search rate limit.
- [x] Establish one response contract for the web app and CLI, including failure states and retrieved sources.

Completion checks should show that anonymous callers cannot mutate an index, malformed requests receive controlled 4xx responses, generated HTML is inert, and missing or failed providers return explicit states within the configured deadline. Tests should cover Groq-only and Gemini-only configuration as well as the existing OpenRouter path.

**Stage 2 — Make index builds and releases recoverable**

- [x] Add isolated build directories and a manifest tying FAISS, SQLite, embedding configuration, and corpus version together.
- [x] Propagate parsing, embedding, SQLite, and filesystem failures to the build command.
- [x] Validate row/vector IDs, counts, dimensions, checksums, and required sources before activation.
- [x] Publish artifacts together, download from one pinned revision, and activate a complete validated build with a rollback path.
- [x] Add readiness that rejects an empty, corrupt, incompatible, or mismatched build and reports generation capability separately.
- [x] Review worker initialization and database connection cleanup under the deployment's preload/thread settings.

Completion checks should inject a failed embedding batch, an unwritable output, a corrupt index, mismatched metadata, and an interrupted release. Every failed replacement must leave the previous build usable after restart. Parallel web searches must continue against one complete build throughout activation.

**Stage 3 — Repair passage identity and ingestion**

- [x] Define canonical scripture, kanda, passage, edition, and chunk fields with stable IDs.
- [x] Normalize the active datasets and report duplicate keys, conflicting text, missing fields, and source counts.
- [x] Preserve question and commentary fields when consolidating Gita records, and preserve Ramayana variants and provenance.
- [x] Fix chunk termination and document the selected chunk-size unit.
- [x] Update exact lookup, source cards, and the verse picker to carry complete references.
- [x] Correct broad scripture filters and ensure selected-source retrieval searches beyond the current global candidate window.
- [x] Produce a replacement build using Stage 2's validation and activation process.

Completion checks should distinguish Gita 1.1 from Bala Kanda 1.1 and Ayodhya Kanda 1.1, return commentary for a Gita query that needs it, and find a requested-source hit outside the first 60 global candidates. Chunk boundary checks should verify complete coverage and absence of redundant trailing chunks. Existing two-field verse callers should receive the documented compatibility behavior.

**Stage 4 — Measure and improve grounded answers**

- [x] Create a reviewed evaluation set covering exact verses, character names, aliases, philosophy, selected-source searches, unsupported questions, modern-life applications, Hindi, and Hinglish.
- [x] Record a baseline for retrieval recall at five, answer support, citation correctness, appropriate abstention, provider failures, latency, and build size.
- [x] Revise generation prompts to use the retrieved evidence, identify insufficient evidence, and return valid passage citations.
- [x] Replace the keyword gate and evaluate its false acceptances and false rejections.
- [x] Record results by scripture and language and compare every retrieval or prompt change with the baseline.

Completion checks should verify every returned citation against the retrieved IDs, manually assess whether cited text supports the answer, and confirm that unsupported questions produce an appropriate response. Rebuild scripts should report ingestion results. Evaluation scripts should report measured quality with explicit expected results.

**Stage 5 — Finish setup and interaction improvements**

- [x] Align dependency declarations and environment examples with the actual web, CLI, and build paths.
- [x] Verify the Windows quick start in a clean Python 3.11 environment.
- [ ] Verify the deployment guide by deploying a validated, pinned index release.
- [x] Fix the setup verifier, CLI sources, provider warnings, hard-coded model label, corpus claims, and readiness display.
- [x] Complete keyboard navigation, dialog focus behavior, narrow-screen sidebar behavior, and long-content scrolling.
- [x] Add automated regression checks for the confirmed defects and run them in CI.

Completion checks should include a fresh Python 3.11 setup, web and CLI smoke checks, a deployment with a pinned build, keyboard-only use, and narrow-screen browser checks. The documented dataset and source counts should be generated from the validated build.

**Decisions that need measurements or product input**

Hybrid keyword/vector retrieval, a reranker, a different embedding model, caching, streaming, conversation history, and broader scripture coverage are candidates for later work. Their necessity is unverified. Use the Stage 4 results and intended usage to choose them. An embedding-model change requires rebuilding the index and comparing retrieval quality across the intended languages.

The current FAISS/SQLite design supports the proposed repair work. A framework rewrite, a different vector database, and additional worker processes need demonstrated requirements and resource measurements. Qdrant code and old deployment files can be reviewed for retirement once the supported operation paths are agreed and documented.

The exact public-deployment rate limit, response deadline, and quality thresholds remain configuration decisions. Establish them from expected traffic and measured behavior. No current accuracy, throughput, or RAM target has been validated by this review.
