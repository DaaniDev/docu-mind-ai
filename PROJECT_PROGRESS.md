# DocuMind AI — Project Progress

## Phase 1 — Project setup and backend foundation ✅
**Implemented**
- Monorepo layout: `backend/`, `frontend/` (Phase 6), `data/`, `docs/`, `.github/workflows/`
- Backend package split by concern: `api`, `core`, `schemas`, `ingestion`, `chunking`, `embeddings`, `vectorstore`, `retrieval`, `generation`, `evaluation` (the latter modules are empty until their phases)
- `core/config.py`: typed settings from `DOCUMIND_*` env vars (upload limits, CORS, Ollama/Gemini config; Gemini key is a `SecretStr`, never returned by the API)
- `core/errors.py`: domain errors with a consistent JSON error shape
- `core/session.py`: `X-Session-ID` validation for per-session isolation (rejects path-traversal-style IDs)
- `GET /api/health`, `GET /api/config` (non-secret config for the frontend)
- Ruff config, pytest config, `.env.example`, `.gitignore`

**Verified (actually executed)**
- `ruff check` and `ruff format --check`: clean
- `pytest`: 6 passed

**Run it**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend
uvicorn app.main:app --reload      # http://localhost:8000/docs
pytest && ruff check .
```

## Phase 2 — Document ingestion and chunking ✅
**Implemented**
- `ingestion/parsers.py`: PDF (pypdf, per-page text, encrypted/corrupt/scanned handling), TXT/MD (UTF-8 with cp1252 fallback, binary rejection), text normalisation. PDF page numbers are kept; TXT/MD have `page = null`
- `ingestion/service.py`: extension allowlist, streaming size limit, `%PDF-` magic-byte check, per-session file quota, filename sanitisation (original name is never used as a path)
- `ingestion/store.py`: per-session filesystem store (`data/uploads/<session>/<doc_id>/`), ID validation against path traversal, delete removes everything for a document
- `chunking/`: three strategies — `fixed`, `overlap` (word-boundary snapped), `sentence` (whole sentences, sentence-level overlap, oversized-sentence fallback). Chunks are built per page, so each carries an exact page number plus start/end character offsets
- API: `POST /api/documents`, `GET /api/documents`, `DELETE /api/documents/{id}`, `GET /api/documents/{id}/chunks?strategy=&chunk_size=&overlap=&limit=` (preview/compare strategies)

**Verified (actually executed)**
- `ruff check` / `ruff format`: clean
- `pytest`: 39 passed (chunk invariants, offsets map back to the source text, session isolation, quotas, size limit, fake/corrupt/blank PDFs, traversal attempts)
- Live smoke test: uploaded a real 2-page PDF with curl, previewed chunks (page numbers correct), `.exe` rejected with 415

**Known limitations**
- Sentence splitting is regex-based; abbreviations such as "Dr. Smith" can cause an early split
- Scanned/image-only PDFs are rejected (no OCR)
- Quota check is not atomic under concurrent uploads from the same session (fine for demo scale)

## Phase 3 — Embeddings and FAISS ✅
**Implemented**
- `embeddings/`: `Embedder` protocol; `SentenceTransformerEmbedder` (all-MiniLM-L6-v2, lazy model load, normalised float32 output); persistent SQLite embedding cache keyed by `sha256(model + text)`; `EmbeddingService` that de-duplicates texts and only embeds cache misses (reports hits/misses/latency)
- `vectorstore/faiss_store.py`: per-session `IndexIDMap2(IndexFlatIP)` (cosine via normalised vectors), JSON chunk-metadata sidecar, atomic persistence (tmp file + `os.replace`), per-document deletion, search with top-k / min-score / document filter, model-mismatch and out-of-sync detection
- `pipeline/indexer.py`: upload → ingest → chunk → embed → index, with full rollback (stored files and vectors) if any step fails
- API: upload now indexes the document and accepts optional form fields `strategy`, `chunk_size`, `overlap`; delete removes vectors + files; `GET /api/index/stats`
- `requirements-ml.txt` keeps PyTorch/sentence-transformers separate from the lightweight test/CI install

**Verified (actually executed)**
- `ruff check` / `ruff format`: clean
- `pytest`: 68 passed, 1 skipped
- Covered: cache hits/misses/persistence/model isolation, 1200-text batch beyond SQLite's variable limit, FAISS top-hit ranking, persistence round-trip, delete-one-document, ID non-reuse after delete, doc-filtered search, session isolation, rollback on embedding failure (503, nothing left on disk)

**NOT verified yet — be honest in the README/demo**
- The real `all-MiniLM-L6-v2` model has not been run: this sandbox cannot reach huggingface.co and PyTorch is not installed here. Unit tests use a deterministic hashing embedder that lives in `tests/fakes.py` only (never imported by the app). Run the real check locally:
  `pip install -r backend/requirements-ml.txt && RUN_INTEGRATION=1 pytest -m integration`

**Known limitations / decisions**
- Flat (exact) index: perfect recall and fine for demo-sized corpora; would switch to IVF/HNSW for large ones
- All session stores stay open in memory and files are never expired — session TTL cleanup is planned for the deployment phase (free hosts have ephemeral disks anyway)
- PyTorch + MiniLM may be tight on Render's 512 MB free tier; the deployment phase will measure this and consider a lighter runtime (e.g. ONNX) if needed
- The embedding cache is global and content-addressed (it stores vectors only, not text)

## Phase 4 — Semantic retrieval and RAG pipeline ✅
**Implemented**
- `retrieval/semantic.py`: embeds the query (through the cache), searches the session's FAISS index with top-k, similarity threshold and optional document filter; reports embed/search timings
- `generation/base.py`: `LLMProvider` protocol and `registry.py` — the RAG pipeline depends only on this interface, so providers are swappable without touching it
- `generation/prompts.py`: strict grounded-answer prompt (use only numbered excerpts, cite as `[n]`, exact "not found" sentence otherwise, document text treated as untrusted data), context budget (`select_context`), follow-up condensing prompt
- `generation/citations.py`: parses `[1]`, `[1][3]`, `[1, 3]`; ignores out-of-range numbers; detects "not found" replies
- `pipeline/rag.py`: follow-up rewriting → retrieve → **guard** → generate → cite. If nothing clears the threshold (or the index is empty) the LLM is never called and the "not found" answer is returned; a model that replies "not found" is normalised to `grounded: false` with no sources. The answer prompt uses the rewritten standalone question and does not replay old assistant turns (avoids stale `[n]` numbers)
- API: `POST /api/search` (retrieval only: ranked chunks, scores, latency) and `POST /api/chat` (answer, grounded flag, cited sources with page numbers and excerpts, latency breakdown, optional `debug` block for developer mode)

**Verified (actually executed)**
- `ruff check` / `ruff format`: clean
- `pytest`: 92 passed, 1 skipped (the skipped one needs the real embedding model)
- Covered: citation parsing, ranking/top-k/threshold, doc filter, PDF page numbers in prompt and sources, guard paths making zero LLM calls, normalised not-found replies, follow-up rewrite (and fallback when rewriting fails), history validation, session isolation, 503 when no provider is registered, context budget

**NOT verified yet**
- No real LLM has answered anything yet. Tests use a scripted `FakeLLM` that exists only in `tests/fakes.py`. In the running app `/api/chat` returns 503 until Phase 5 registers the Ollama and Gemini providers
- Real embedding quality / a sensible default threshold (currently 0.25) must be tuned with MiniLM; Phase 8 evaluation will measure this

## Phase 5 — Ollama and Gemini integrations ✅
**Implemented**
- `generation/ollama.py`: `/api/chat` (blocking + NDJSON streaming) and `/api/tags` model list; clear errors for "Ollama not running", timeouts and "model not pulled" (suggests `ollama pull <model>`)
- `generation/gemini.py`: REST `generateContent` / `streamGenerateContent?alt=sse` / model list. Request format checked against Google's current API reference: key sent in the `x-goog-api-key` header (never in the URL), system prompt via `systemInstruction`. The key is redacted from every error message; 429 maps to a quota error, 401/403/invalid-key to a clear config error, blocked prompts and "thinking model used the whole token budget" are reported explicitly. Model names are validated (no path injection)
- `generation/registry.py`: provider factory. **Cloud mode never uses Ollama** (`effective_default_provider` is Gemini and requesting Ollama returns a clear 503); Gemini without a server-side key returns a clear 503
- Pipeline refactored into `_prepare` / `_finalize` so blocking and streaming share one code path (guard, citations and not-found handling are identical)
- `POST /api/chat/stream` (Server-Sent Events): `retrieved` (candidate sources, so cards can render before the answer), `token`*, then `done` (the authoritative answer, citations and latency) or `error`. Internal exception text is never sent to the client
- `GET /api/providers/{name}/models` for the model selector; `/api/config` now includes each provider's configured model

**Verified (actually executed)**
- `ruff` clean; `pytest`: 130 passed, 1 skipped (the skip is still the real-MiniLM test)
- Providers tested against mocked HTTP (`httpx.MockTransport`): request shapes, header-only key, streaming parsers, every error mapping, key redaction, pagination, registry and cloud-mode rules
- Live smoke test with real uvicorn + real sockets against a **stand-in Ollama server I wrote** (not real Ollama): SSE events arrived incrementally (~0.4 s apart), blocking `/api/chat` worked

**NOT verified yet**
- Real Ollama and the real Gemini API have not been called from this sandbox. Gemini's response shape is implemented from Google's docs and has only been exercised against mocks; check it with your own key (see below)
- Which Gemini models are available on the **free API tier** could not be confirmed from the docs I could retrieve at the time. Update (Nov 2026): Gemini 2.5 models were shut down on 16 Oct 2026, so the default is now `gemini-3.5-flash-lite` (stable, free tier). Use `/api/providers/gemini/models` to see what your key allows
- The real MiniLM embeddings (integration test) are still unrun

**Try it locally**
```powershell
# Ollama:  ollama pull llama3.2   (then keep Ollama running)
# Gemini:  $env:DOCUMIND_GEMINI_API_KEY="your-key"
uvicorn app.main:app --reload     # from backend/, needs requirements-ml.txt for real embeddings
```

## Phase 6 — React frontend and API integration ✅
**Implemented**
- `frontend/`: React 19 + TypeScript (strict) + Vite 8 + Tailwind CSS 4. Requires Node.js 22.12+
- Typed API layer (`src/types/api.ts` mirrors the Pydantic schemas; `src/lib/api.ts`): consistent error handling for both backend error shapes, `X-Session-ID` on every request, upload progress via `XMLHttpRequest`, streaming chat over `fetch` + a spec-compliant incremental SSE parser (`src/lib/sse.ts`)
- Session isolation in the browser: random session ID kept in `localStorage`; "New session" starts an empty library and chat
- Documents sidebar: upload by picker or drag-and-drop anywhere, client-side checks (type, size, file quota) before any bytes are sent, per-file progress then an indexing state, cancel, delete with confirmation, and per-document checkboxes that limit which documents answers draw on (`doc_ids`)
- Chat: question-and-answer log (not chat bubbles), answers set in a reading serif and streamed token by token, a stop button, persisted chat history, and clear chat. Not-found answers are shown as such with advice instead of sources; errors offer "Ask again"; follow-ups show the rewritten search question when it changed
- Citations: `[n]` markers become highlighter-style buttons; clicking one opens that source and sweeps a highlight across the passage. Source cards show file name, PDF page and an expandable excerpt
- Settings panel, driven by `/api/config`: provider (Ollama/Gemini, unavailable ones disabled with the reason), model list from `/api/providers/{name}/models`, top-K, similarity threshold, search method and reranking (shown, disabled until the server reports support in Phase 7), and chunking strategy/size/overlap for new uploads. Reset to server defaults
- Developer mode + Inspector: question as searched, provider/model, top-K, threshold, passages sent to the model, prompt size, a per-stage latency bar (rewrite, embed, search, generate), and every retrieved passage with its score against the threshold and whether it was cited
- Connection screen for a sleeping free-tier backend ("Starting the server") and a clear error with retry
- Responsive: docked sidebar and panel on wide screens, drawers on tablet and mobile; keyboard focus styles, ARIA roles, reduced-motion support
- Design: reading-room green, cool paper and one highlighter yellow reserved for evidence; Literata for answers, Atkinson Hyperlegible Next for UI; fonts self-hosted via Fontsource (no third-party font requests)

**Backend changes for the UI**
- `/api/config` now returns retrieval defaults (`top_k`, `max_top_k`, `threshold`, supported `modes`, `reranking`), chunking defaults and limits, and `model_selection`
- `ChatRequest.model`: optional per-request model override, validated (no path segments). Allowed by default in local mode, blocked in cloud mode (`DOCUMIND_ALLOW_MODEL_SELECTION` overrides) so a public demo can't switch the server's key to another model
- `standalone_question` is now only returned when the rewrite actually changed the question

**Verified (actually executed)**
- Backend: `ruff` clean; `pytest`: 144 passed, 1 skipped (the real-MiniLM integration test)
- Frontend: `eslint` clean (incl. React Compiler hook rules), `tsc -b` clean, `vite build` OK (≈139 kB gzipped JS); `vitest`: 38 passed (SSE parser incl. chunk boundaries and CRLF, citation linking, API client and stream error paths, chat reducer and history, settings resolution, upload validation, answer/citation/source components)
- Browser end to end in headless Chrome against the real FastAPI app over real sockets: upload of a 3-page PDF and a Markdown file, streamed answer, citation click opening the right excerpt, developer-mode inspector, follow-up rewrite, not-found path, model list, reload keeping chat history, mobile drawers. No console errors. For this run the embedder was the test-only hashing embedder and the LLM a stand-in server speaking Ollama's API, both outside the repo, because this sandbox can't download MiniLM or run Ollama

**NOT verified yet**
- The UI has not been run against real Ollama, real Gemini or the real MiniLM model
- Only Chrome was tested (desktop and a mobile viewport); Firefox and Safari have not been checked

**Run it**
```bash
cd backend && uvicorn app.main:app --reload     # terminal 1
cd frontend && npm install && npm run dev       # terminal 2 → http://localhost:5173
```

### Update: own Gemini key, Gemini-only UI, 50 MB uploads
- Users can paste their own Gemini API key in Settings. It is sent per request in an `X-Gemini-Key` header (chat, streaming chat, model list only), takes precedence over the server's key, is validated without being echoed back, and is never stored or logged by the server. In the browser it lives in sessionStorage, or localStorage if the user ticks "Remember on this device". Turn off with `DOCUMIND_ALLOW_USER_API_KEYS=false`
- With their own key, users may choose the Gemini model even where the server locks model choice (cloud mode)
- Without any key, the composer is disabled with an "Add key" prompt instead of failing on send; an empty `DOCUMIND_GEMINI_API_KEY=` no longer counts as configured
- Ollama is hidden in the UI for now (`VITE_PROVIDERS`, default `gemini`; set `gemini,ollama` to show it again). The backend still supports it
- Upload limit raised to 50 MB (`DOCUMIND_MAX_UPLOAD_MB`, max 100)
- Fixed: choosing a model without first clicking a provider was ignored
- Verified: backend 157 passed / 1 skipped (13 new tests); frontend 48 passed (10 new); headless-Chrome run against a stand-in Gemini API that accepts one key only: wrong key shows Google's rejection, right key lists models, answer streams with the chosen model, the key never appears in server logs or localStorage. NOT verified against Google's real API from here

## Cloud-ready step — ONNX embeddings, background indexing, free-tier limits, Docker, CI ✅
Goal: run on a free 512 MB / 0.25 vCPU container (SnapDeploy) with files as large as that
safely allows. PyTorch alone needs ≈ 830 MB with the model loaded, so the engine had to change.

**Implemented**
- Embeddings run through ONNX Runtime with the official 8-bit `all-MiniLM-L6-v2` export
  (`embeddings/onnx_embedder.py`; picks the ARM64 or x86 file automatically). Same tokenizer,
  mean pooling and normalisation as Sentence Transformers. PyTorch is optional
  (`DOCUMIND_EMBEDDING_BACKEND=sentence-transformers`, `requirements-torch.txt`)
- Memory: one embedding thread in cloud mode, no busy-waiting, ONNX's arena shrunk after each
  batch, glibc tuned in the image, `malloc_trim` after large jobs, uploads streamed to disk in
  1 MB pieces, PDFs parsed page by page with pypdf's object cache cleared, page text written
  to disk one page at a time
- Background indexing: the upload request only checks the file and saves it (HTTP 202).
  A single worker then reads the file, checks the page and text limits, and embeds the
  passages with progress, so nothing depends on a proxy's request timeout. Documents show
  "Waiting for N other documents", "Reading the file", "Indexing N%" or the error. Deleting a
  document cancels its job, and a job lost to a restart is reported on the document
- Text limits separate from file size: 50 MB files, 2,000 PDF pages, 10,000 passages per
  document, 15,000 per session. Idle sessions' indexes are unloaded beyond 20,000 passages in
  memory and reload from disk, and an index being written is never unloaded
- Document metadata writes and deletes share one lock (no half-written JSON, no delete racing
  a write, which on Windows would fail)
- `Dockerfile` (no PyTorch, model baked in, non-root, health check, `$PORT`), `docker-compose.yml`
  (API with a 512 MB limit + nginx-served frontend), `frontend/wrangler.jsonc` for Cloudflare
- GitHub Actions: backend lint + tests + real-model tests, an embedding-quality job comparing
  ONNX 8-bit with PyTorch full precision, frontend lint/typecheck/tests/build, and a
  memory-budget job that runs the built image with `--memory=512m --cpus=0.25`, indexes
  documents end to end and fails above 350 MB
- `scripts/prepare_model.py` (bake the model), `scripts/smoke_test.py` (end-to-end check
  against a running server, with an optional container memory check)
- Frontend: progress and waiting states on document rows, the composer waits for indexing,
  and a sleeping server gets retried for two minutes with an "open the server" link after 20 s
- Docs: README rewritten, [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (SnapDeploy + Cloudflare steps,
  limits, measurements)

**Verified (actually executed)**
- Backend: `ruff` clean; `pytest`: 190 passed, 2 skipped (the real-model tests, which need a
  download this sandbox blocks)
- Frontend: `eslint`, `tsc -b` clean; `vitest`: 57 passed
- Inside a cgroup limited to 512 MB and 0.25 CPU, with a stand-in model of exactly MiniLM's
  architecture and size: the CI smoke test passed (50-page PDF ready in 22 s, 1 MB of text in
  179 s, peak 224 MB); a 2,214-page PDF was accepted in 3.4 s and then rejected on its row with the page-limit
  message; queue position and cancel-on-delete worked across sessions
- Measured and fixed along the way: the glibc settings alone halved embedding speed (3.9 vs
  8.7 passages/s at 0.25 CPU); keeping ONNX's arena and shrinking it per batch restored full
  speed with the lowest leftover memory (table in DEPLOYMENT.md)
- PyTorch vs ONNX 8-bit speed on one thread: 45 vs 40 passages/s, so the gain is memory only
- The Docker image's install and model-baking steps ran in a clean virtual environment
  (286 MB of packages, no PyTorch)

**NOT verified yet**
- The Docker image has not been built here (Docker Hub is blocked); CI builds it
- A document near the 10,000-passage cap at 0.25 CPU: one run (1,130-page PDF) was still at
  3% after several minutes and was stopped before the cause was found. Check this next
- Nothing deployed to SnapDeploy or Cloudflare yet. SnapDeploy's ARM64 CPU speed and its
  request timeout are unknown
- The real MiniLM model (and the ONNX vs PyTorch similarity check) and real Gemini have not
  run from this sandbox; both are covered by CI or need your key

**Update your local setup**
```bash
pip install -r backend/requirements-dev.txt     # new: onnxruntime, tokenizers, huggingface_hub
cd backend && python scripts/prepare_model.py   # optional: download the model now (~25 MB)
```

## Phase 7 — Hybrid retrieval (BM25 + RRF) and reranking ⏳ next
