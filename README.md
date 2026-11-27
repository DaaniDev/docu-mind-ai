# DocuMind AI

A retrieval-augmented generation (RAG) assistant: upload PDF, TXT or Markdown files, ask
questions, and get answers that cite the exact passage (and PDF page) they came from. When the
documents don't contain the answer, it says so instead of guessing.

Work in progress. See [PROJECT_PROGRESS.md](PROJECT_PROGRESS.md) for what is built and verified,
and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for free hosting.

## Stack

- **Backend:** Python, FastAPI, Pydantic, FAISS
- **Embeddings:** Sentence Transformers' `all-MiniLM-L6-v2`, run through ONNX Runtime (8-bit)
- **LLMs:** Gemini API (users can bring their own key), Ollama supported in the backend
- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS 4

## Why ONNX instead of PyTorch

The free hosting tiers this demo targets have 512 MB of RAM. Measured with a model of exactly
`all-MiniLM-L6-v2`'s size, inside a 512 MB / 0.25 CPU cgroup:

| | Memory with the model loaded |
|---|---|
| PyTorch + sentence-transformers | ≈ 830 MB (does not fit) |
| ONNX Runtime, official 8-bit export | ≈ 170 MB |

Same model, same mean pooling and normalisation; only the engine running it changes. Speed
is about the same (one CPU thread: 40 passages/s for ONNX 8-bit, 45 for PyTorch), so the
gain is memory, not speed. CI compares its vectors with PyTorch's full-precision ones on
the real model. PyTorch stays available as an option
(`DOCUMIND_EMBEDDING_BACKEND=sentence-transformers`, `requirements-torch.txt`).

## Run locally

You need Python 3.11+, Node.js 22.12+, and a Gemini API key (users can also paste their own
key in the app's Settings).

**1. Backend** (from the repository root)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r backend/requirements-dev.txt
cp .env.example .env               # then add DOCUMIND_GEMINI_API_KEY, or leave it empty
cd backend && uvicorn app.main:app --reload
```

The embedding model (~25 MB) downloads on first use; `python scripts/prepare_model.py`
fetches it ahead of time. API docs are at http://localhost:8000/docs.

**2. Frontend** (in a second terminal)

```bash
cd frontend
npm install
npm run dev                        # http://localhost:5173
```

In development, Vite forwards `/api` to `http://127.0.0.1:8000`, so no CORS setup is needed.

**Or with Docker:** `docker compose up --build`, then http://localhost:8080. The API runs with
the same 512 MB memory limit as the free hosting tier.

## Limits

Uploads are indexed in the background with a progress bar. Memory and indexing time depend on
how much *text* a file holds, so text is limited separately from file size. Defaults are sized
for a 512 MB free tier; raise them in `.env` on a bigger machine. See
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#limits-and-measurements) for the measurements.

## Checks

```bash
cd backend && ruff check . && pytest
cd backend && RUN_INTEGRATION=1 pytest -m integration    # real model, downloads ~25 MB
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

GitHub Actions runs all of these, plus a memory-budget test that builds the Docker image, runs
it with 512 MB and 0.25 CPU, indexes documents end to end and fails if peak memory is too high.
