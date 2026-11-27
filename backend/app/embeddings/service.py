"""Embedding service: cache-aware, de-duplicating batch embedding."""

import time
from dataclasses import dataclass

import numpy as np

from app.embeddings.base import Embedder
from app.embeddings.cache import EmbeddingCache


@dataclass(frozen=True)
class EmbedResult:
    vectors: np.ndarray
    cache_hits: int
    cache_misses: int
    seconds: float


class EmbeddingService:
    def __init__(self, embedder: Embedder, cache: EmbeddingCache) -> None:
        self.embedder = embedder
        self.cache = cache

    @property
    def model_name(self) -> str:
        return self.embedder.model_name

    def embed(self, texts: list[str]) -> EmbedResult:
        t0 = time.perf_counter()
        if not texts:
            empty = np.zeros((0, self.embedder.dimension), dtype=np.float32)
            return EmbedResult(empty, 0, 0, time.perf_counter() - t0)

        keys = [self.cache.key(t) for t in texts]
        cached = self.cache.get_many(keys)

        # embed each distinct uncached text once
        todo: dict[str, str] = {}
        for key, text in zip(keys, texts, strict=True):
            if key not in cached and key not in todo:
                todo[key] = text
        if todo:
            new = self.embedder.embed(list(todo.values()))
            fresh = dict(zip(todo.keys(), new, strict=True))
            self.cache.put_many(fresh)
            cached.update(fresh)

        vectors = np.stack([cached[k] for k in keys]).astype(np.float32, copy=False)
        misses = sum(1 for k in keys if k in todo)
        return EmbedResult(vectors, len(keys) - misses, misses, time.perf_counter() - t0)
