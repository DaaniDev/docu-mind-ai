"""Picks the embedding engine. Both run the same model and return the same kind of vectors."""

from functools import lru_cache

from app.core.config import Settings
from app.embeddings.base import Embedder


@lru_cache(maxsize=4)
def _cached(backend: str, model: str, onnx_file: str, batch: int, threads: int) -> Embedder:
    if backend == "sentence-transformers":
        from app.embeddings.sentence_transformer import SentenceTransformerEmbedder

        return SentenceTransformerEmbedder(model, batch)
    from app.embeddings.onnx_embedder import OnnxEmbedder

    return OnnxEmbedder(model, onnx_file, batch, threads)


def embedder_for(settings: Settings) -> Embedder:
    """Process-wide singleton per configuration (construction is cheap; models load lazily)."""
    return _cached(
        settings.embedding_backend,
        settings.embedding_model,
        settings.embedding_onnx_file,
        settings.embedding_batch_size,
        settings.effective_embedding_threads,
    )
