# DocuMind API. Builds for x86-64 and ARM64 (SnapDeploy builds ARM64); the right 8-bit model
# file is picked automatically. Runs in 512 MB: no PyTorch, one worker, one thread.
FROM python:3.13-slim

# MALLOC_*: glibc hands large freed blocks straight back to the OS and keeps fewer per-thread
# arenas. Measured on 7,595 passages in 512 MB, with ONNX Runtime's arena on and shrunk after
# each batch (the code's default): peak 262 MB and 180 MB afterwards, at full speed. Without
# them the peak was 414 MB. (They halve the speed if the ONNX arena is turned off.)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/app/models \
    TOKENIZERS_PARALLELISM=false \
    OMP_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2 \
    MALLOC_MMAP_THRESHOLD_=131072 \
    MALLOC_TRIM_THRESHOLD_=131072

WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt

COPY backend/app ./app
COPY backend/scripts ./scripts

# Bake the model into the image so a cold start never downloads it, then forbid network
# lookups at runtime.
RUN python scripts/prepare_model.py
ENV HF_HUB_OFFLINE=1

RUN useradd --create-home --uid 10001 documind \
    && mkdir -p /app/data \
    && chown -R documind:documind /app/data /app/models
USER documind

ENV DOCUMIND_DATA_DIR=/app/data \
    PORT=8000
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '8000')}/api/health\", timeout=4)"

# Hosts set PORT; listen on all interfaces. One worker: a second would double the memory.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-keep-alive 75"]
