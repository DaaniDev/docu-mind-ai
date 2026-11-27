"""all-MiniLM-L6-v2 through ONNX Runtime, without PyTorch.

Same model and the same post-processing as Sentence Transformers (mean pooling over real
tokens, then L2 normalisation), using the official 8-bit ONNX export from the model repo.
Measured with an identically sized model: ~215 MB with the model loaded, versus ~830 MB for
the PyTorch stack, which is what lets the API run on 512 MB free hosting.
"""

import logging
import platform
import threading
from pathlib import Path
from typing import Any

import numpy as np

from app.core.errors import ServiceUnavailable

logger = logging.getLogger(__name__)

MAX_SEQ_LENGTH = 256  # all-MiniLM-L6-v2's sentence_bert_config.json
TOKENIZER_FILE = "tokenizer.json"


def default_onnx_file(machine: str | None = None) -> str:
    """The official 8-bit export that suits this CPU."""
    machine = (machine or platform.machine()).lower()
    if machine in ("arm64", "aarch64"):
        return "onnx/model_qint8_arm64.onnx"
    return "onnx/model_quint8_avx2.onnx"  # x86-64 with AVX2 (virtually every CPU since 2013)


class OnnxEmbedder:
    """Loads lazily on first use, so the API starts (and passes health checks) quickly."""

    def __init__(
        self,
        model_name: str,
        onnx_file: str = "",
        batch_size: int = 8,
        threads: int = 1,
    ) -> None:
        self._model_name = model_name
        self._onnx_file = onnx_file or default_onnx_file()
        self._batch_size = batch_size
        self._threads = threads
        self._lock = threading.Lock()
        self._session: Any = None
        self._run_options: Any = None
        self._tokenizer: Any = None
        self._inputs: set[str] = set()
        self._dimension: int | None = None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def onnx_file(self) -> str:
        return self._onnx_file

    def _resolve(self, filename: str) -> Path:
        """A file from a local model directory, or downloaded from the Hugging Face Hub."""
        local = Path(self._model_name)
        if local.is_dir():
            path = local / filename
            if not path.is_file():
                raise ServiceUnavailable(f"Embedding model file '{filename}' not found in {local}.")
            return path
        try:
            from huggingface_hub import hf_hub_download
        except ImportError as exc:
            raise ServiceUnavailable("huggingface_hub is not installed.") from exc
        try:
            return Path(hf_hub_download(self._model_name, filename))
        except Exception as exc:
            logger.exception("Embedding model download failed")
            raise ServiceUnavailable(
                f"Could not download the embedding model '{self._model_name}'. "
                "Check the internet connection, or run scripts/prepare_model.py."
            ) from exc

    def _load(self) -> None:
        with self._lock:
            if self._session is not None:
                return
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer
            except ImportError as exc:
                raise ServiceUnavailable(
                    "onnxruntime and tokenizers are not installed (see requirements.txt)."
                ) from exc

            logger.info("Loading embedding model %s (%s)", self._model_name, self._onnx_file)
            tokenizer = Tokenizer.from_file(str(self._resolve(TOKENIZER_FILE)))
            tokenizer.enable_truncation(MAX_SEQ_LENGTH)
            pad_id = tokenizer.token_to_id("[PAD]")
            tokenizer.enable_padding(pad_id=pad_id or 0, pad_token="[PAD]")

            options = ort.SessionOptions()
            if self._threads > 0:
                options.intra_op_num_threads = self._threads
            options.inter_op_num_threads = 1
            # Keep ONNX Runtime's memory arena (without it, every operator allocates and
            # frees its buffers through malloc, which with the image's malloc settings ran at
            # half speed), but shrink it after each batch (see _run_options) so the working
            # memory goes back instead of staying at its high-water mark. Measured on 7,595
            # passages in 512 MB: 8.4 passages/s at 0.25 CPU, peak 262 MB, 180 MB afterwards.
            # Don't busy-wait either: spinning burns a fractional vCPU's quota.
            options.enable_cpu_mem_arena = True
            options.enable_mem_pattern = False
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            run_options = ort.RunOptions()
            run_options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")
            try:
                session = ort.InferenceSession(
                    str(self._resolve(self._onnx_file)), options, providers=["CPUExecutionProvider"]
                )
            except ServiceUnavailable:
                raise
            except Exception as exc:
                logger.exception("ONNX model load failed")
                raise ServiceUnavailable(
                    f"Could not load embedding model file '{self._onnx_file}'."
                ) from exc
            self._tokenizer = tokenizer
            self._inputs = {i.name for i in session.get_inputs()}
            self._run_options = run_options
            self._session = session

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self._dimension = int(self._encode(["dimension probe"]).shape[1])
        return self._dimension

    def _encode(self, texts: list[str]) -> np.ndarray:
        self._load()
        encodings = self._tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in encodings], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = self._session.run(None, feed, self._run_options)[0]  # (batch, tokens, dim)
        # Mean pooling over real tokens only, then L2 normalisation (as Sentence Transformers).
        weights = mask[..., None].astype(np.float32)
        pooled = (hidden * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return (pooled / np.clip(norms, 1e-12, None)).astype(np.float32)

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        # Batch texts of similar length together to minimise padding, then restore order.
        order = np.argsort([len(t) for t in texts], kind="stable")
        parts: list[np.ndarray] = []
        for start in range(0, len(texts), self._batch_size):
            batch = [texts[i] for i in order[start : start + self._batch_size]]
            parts.append(self._encode(batch))
        sorted_vectors = np.vstack(parts)
        out = np.empty_like(sorted_vectors)
        out[order] = sorted_vectors
        if self._dimension is None:
            self._dimension = int(out.shape[1])
        return np.ascontiguousarray(out, dtype=np.float32)
