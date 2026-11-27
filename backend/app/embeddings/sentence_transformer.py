"""Sentence Transformers embedder (default: all-MiniLM-L6-v2, 384 dimensions)."""

import logging
import threading
from functools import lru_cache
from typing import Any

import numpy as np

from app.core.errors import ServiceUnavailable

logger = logging.getLogger(__name__)


class SentenceTransformerEmbedder:
    """Loads the model lazily on first use so app start-up stays fast."""

    def __init__(self, model_name: str, batch_size: int = 32) -> None:
        self._model_name = model_name
        self._batch_size = batch_size
        self._model: Any = None
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                try:
                    from sentence_transformers import SentenceTransformer
                except ImportError as exc:
                    raise ServiceUnavailable(
                        "sentence-transformers is not installed (see requirements-torch.txt)."
                    ) from exc
                try:
                    logger.info("Loading embedding model %s", self._model_name)
                    self._model = SentenceTransformer(self._model_name)
                except Exception as exc:
                    logger.exception("Embedding model load failed")
                    raise ServiceUnavailable(
                        f"Could not load embedding model '{self._model_name}'."
                    ) from exc
            return self._model

    @property
    def dimension(self) -> int:
        dim = self._load().get_sentence_embedding_dimension()
        if dim is None:  # pragma: no cover
            raise ServiceUnavailable("Embedding model did not report its dimension.")
        return int(dim)

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        vectors = self._load().encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.ascontiguousarray(vectors, dtype=np.float32)


@lru_cache(maxsize=2)
def load_embedder(model_name: str, batch_size: int) -> SentenceTransformerEmbedder:
    """Process-wide singleton per model (construction is cheap; the model loads lazily)."""
    return SentenceTransformerEmbedder(model_name, batch_size)
