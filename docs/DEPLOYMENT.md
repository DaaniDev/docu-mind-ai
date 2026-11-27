# Deploying DocuMind AI for free

The API runs as one Docker container on **SnapDeploy**'s free tier. The React app is a static
build served by **Cloudflare** (Workers static assets, or Pages). Gemini answers the questions,
with either your key on the server or each visitor's own key.

```
browser ──> Cloudflare (static React build) ──> SnapDeploy container (FastAPI, ONNX, FAISS) ──> Gemini API
```

Free-tier details below were checked in November 2026 and change often. Check the providers'
pages before relying on them.

## 1. Backend on SnapDeploy

The free tier gives one container with 512 MB of RAM and 0.25 vCPU. It sleeps after about
15 minutes without traffic and has no persistent disk. The Dockerfile in the repository root
is built for that:

- ONNX Runtime with the 8-bit `all-MiniLM-L6-v2` (no PyTorch). The model is baked into the
  image, so a cold start never downloads it
- one Uvicorn worker, one embedding thread, glibc tuned to hand memory back
- listens on `0.0.0.0:$PORT` and declares `EXPOSE 8000`. `/` and `/health` answer 200 for the
  platform's health check, and `/api/health` is the app's own

**Steps**

1. Push the repository to GitHub.
2. In SnapDeploy: Containers → Deploy Your Application → GitHub, then pick the repository and
   branch. The Dockerfile at the root is used as written, and the port comes from its `EXPOSE`
   line.
3. Set these environment variables on the container before the first deploy:

| Variable | Value | Why |
|---|---|---|
| `DOCUMIND_ENVIRONMENT` | `cloud` | Gemini only (no Ollama), one embedding thread, model choice locked to the server's model unless a visitor brings a key |
| `DOCUMIND_CORS_ORIGINS` | your frontend URL, e.g. `https://documind.<you>.workers.dev` | Without it the browser blocks every request. Comma-separate several origins |
| `DOCUMIND_GEMINI_API_KEY` | your key (optional) | Leave unset if visitors bring their own key. Keep it here, never in the repository |
| `DOCUMIND_ALLOW_USER_API_KEYS` | `true` (default) | Lets visitors paste their own key in Settings. It is sent per request and never stored or logged |

SnapDeploy also reads `.env.example` and may offer every variable in it. The defaults are
fine to keep, **except `DOCUMIND_CORS_ORIGINS`**: change it from `http://localhost:5173` to
your frontend URL.

4. Deploy, then open `https://<your-container>/api/health`. It should answer
   `{"status":"ok", ...}`.

With your key on the server, anyone with the link spends your Gemini quota. For a public demo,
leaving `DOCUMIND_GEMINI_API_KEY` unset (every visitor brings their own key) is the safer
default.

## 2. Frontend on Cloudflare

The app reads the API's address at build time from `VITE_API_BASE_URL`. If the backend URL
changes, rebuild the frontend.

**Workers static assets (what Cloudflare recommends for new projects).**
`frontend/wrangler.jsonc` already serves `dist/` as a single-page app. In the Cloudflare
dashboard: Workers & Pages → Create → Import a repository, then set:

| Setting | Value |
|---|---|
| Root directory | `frontend` |
| Build command | `npm run build` |
| Deploy command | `npx wrangler deploy` (the default) |
| Build variables | `VITE_API_BASE_URL` = `https://<your-container>` (no trailing slash), `NODE_VERSION` = `22` |

Or from your machine:

```bash
cd frontend
npm ci
VITE_API_BASE_URL=https://<your-container> npm run build   # PowerShell: $env:VITE_API_BASE_URL="..."; npm run build
npx wrangler deploy
```

**Pages (also works).** Root directory `frontend`, build command `npm run build`, output
directory `dist`, with the same two variables.

Then put the frontend's URL in the backend's `DOCUMIND_CORS_ORIGINS` and redeploy the backend.

## 3. What visitors will see on the free tier

- **Waking up.** After about 15 idle minutes the container sleeps, and the first visit wakes
  it, which takes up to about a minute. The app shows "Starting the server" and keeps retrying
  for two minutes. SnapDeploy only wakes the container for a browser visit, not for scripted
  requests, so after 20 seconds the app also offers a link that opens the server in a new tab.
- **Uploads are temporary.** There is no persistent disk. When the container sleeps,
  restarts or is redeployed, uploaded documents and indexes are gone and visitors upload them
  again. Treat a session as a demo, not storage.
- **Indexing takes a while on 0.25 vCPU.** About 8 passages per second, measured (see below).
  The upload returns as soon as the file is saved. Reading, the page and text limits, and
  embedding then run in the background with a progress bar, so no step depends on a proxy
  timeout. One document is processed at a time across all visitors, and a waiting document
  says how many are ahead of it.
- **Leaving during indexing.** While the tab is open it polls every 3 seconds, which keeps the
  container awake. If everyone leaves, the container can fall asleep mid-job. The document then
  says "Indexing stopped because the server restarted" and can be removed and uploaded again.
- **Rate limit.** SnapDeploy allows about 100 requests a minute per IP address, which is well
  above what one visitor uses.

## Limits and measurements

Memory and time depend on how much **text** a file has, not on its size in MB, so text is
limited separately from file size. "Passages" are the ~800-character chunks that get embedded,
and a typical report page makes about 5.

| Setting | Default | Variable |
|---|---|---|
| File size | 50 MB | `DOCUMIND_MAX_UPLOAD_MB` |
| Files per session | 5 | `DOCUMIND_MAX_FILES_PER_SESSION` |
| PDF pages | 2,000 | `DOCUMIND_MAX_PDF_PAGES` |
| Passages per document | 10,000 (~2,000 pages) | `DOCUMIND_MAX_PASSAGES_PER_DOCUMENT` |
| Passages per session | 15,000 | `DOCUMIND_MAX_PASSAGES_PER_SESSION` |
| Passages kept in memory, all sessions | 20,000 (idle sessions are unloaded and reload from disk) | `DOCUMIND_MAX_PASSAGES_IN_MEMORY` |

A file over a limit is rejected before any embedding starts, with a message on the document
that says which limit it hit and what to do. On a machine with more RAM and CPU, raise these in
`.env`. `.env.example` lists larger values.

**Measured** in a Linux cgroup limited to 512 MB and 0.25 CPU (how SnapDeploy's free tier is
described), running the API with the Docker image's settings. The embedding model was a stand-in
with exactly `all-MiniLM-L6-v2`'s architecture and size, because this sandbox could not download
the real one. Passages averaged ~170 tokens, like ordinary English text.

| Workload | Passages | Ready after | Peak memory |
|---|---|---|---|
| 50-page PDF | 250 | 22 s | 224 MB (both files, one run) |
| 1 MB text file | 1,463 | 179 s | |

- Upload requests return in 0.1 s (5 MB PDF) to 3.4 s (10 MB PDF while another file was being
  read), whatever the file's length
- Embedding: 8.2–8.7 passages/s at 0.25 CPU, so the 10,000-passage cap should take about
  20 minutes. Not confirmed end to end: a 1,130-page PDF (9,327 passages) was still at 3%
  after several minutes in one run, and that run was stopped before the cause was found
- Search across a ready document: under 0.1 s

**Why these settings.** Same 7,595-passage text file, 512 MB, full CPU:

| Allocator setup | Time | Peak | Left in use afterwards |
|---|---|---|---|
| glibc defaults (fewer arenas only) | 185 s | 414 MB | 201 MB |
| tuned glibc, ONNX arena off | 358 s | 254 MB | 190 MB |
| tuned glibc, ONNX arena kept (never shrunk) | 165 s | 296 MB | 285 MB |
| **tuned glibc, ONNX arena shrunk after each batch (shipped)** | 186 s | 262 MB | 180 MB |

PyTorch (`sentence-transformers`) needs about 830 MB with the model loaded, so it cannot run
on this tier at all. It is still available for bigger machines
(`DOCUMIND_EMBEDDING_BACKEND=sentence-transformers` with `backend/requirements-torch.txt`).

CI re-checks the memory budget on every push: it builds the real image, runs it with
`--memory=512m --cpus=0.25`, indexes a 50-page PDF and 1 MB of text with the real model, and
fails if peak memory goes above 350 MB.

## Not verified yet

- The Docker image has not been built here (Docker Hub is blocked in this sandbox). The same
  steps ran in a clean virtual environment, and CI builds the image.
- Nothing has been deployed to SnapDeploy or Cloudflare from here. SnapDeploy builds for ARM64,
  and how fast its 0.25 vCPU is compared with the x86 CPU measured above is unknown, as is its
  request timeout (uploads don't depend on it any more).
- The real `all-MiniLM-L6-v2` and real Gemini have not been run from this sandbox. CI runs the
  real model, including a check that the 8-bit ONNX vectors match PyTorch's.
