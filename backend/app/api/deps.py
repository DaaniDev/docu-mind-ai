import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Header

from app.core.config import Settings, get_settings
from app.core.errors import ValidationFailed
from app.core.session import get_session_id
from app.embeddings.base import Embedder
from app.embeddings.cache import EmbeddingCache
from app.embeddings.factory import embedder_for
from app.embeddings.service import EmbeddingService
from app.generation.base import LLMProvider
from app.generation.registry import create_provider
from app.ingestion.service import IngestionService
from app.pipeline.indexer import DocumentIndexer
from app.pipeline.jobs import IndexingJobs
from app.retrieval.semantic import SemanticRetriever
from app.vectorstore.faiss_store import VectorStoreManager

SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[str, Depends(get_session_id)]


def get_embedder(settings: SettingsDep) -> Embedder:
    return embedder_for(settings)


EmbedderDep = Annotated[Embedder, Depends(get_embedder)]


def get_ingestion_service(settings: SettingsDep) -> IngestionService:
    return IngestionService(settings)


IngestionDep = Annotated[IngestionService, Depends(get_ingestion_service)]


@lru_cache
def _manager(index_dir: str, model_name: str, max_passages: int) -> VectorStoreManager:
    return VectorStoreManager(Path(index_dir), model_name, max_passages)


def get_vector_manager(settings: SettingsDep, embedder: EmbedderDep) -> VectorStoreManager:
    return _manager(str(settings.index_dir), embedder.model_name, settings.max_passages_in_memory)


VectorsDep = Annotated[VectorStoreManager, Depends(get_vector_manager)]


def get_embedding_service(settings: SettingsDep, embedder: EmbedderDep) -> EmbeddingService:
    cache = EmbeddingCache(settings.cache_dir / "embeddings.sqlite", embedder.model_name)
    return EmbeddingService(embedder, cache)


EmbeddingServiceDep = Annotated[EmbeddingService, Depends(get_embedding_service)]


@lru_cache
def get_jobs() -> IndexingJobs:
    """One indexing worker per process."""
    return IndexingJobs()


JobsDep = Annotated[IndexingJobs, Depends(get_jobs)]


def get_indexer(
    settings: SettingsDep, embeddings: EmbeddingServiceDep, vectors: VectorsDep, jobs: JobsDep
) -> DocumentIndexer:
    return DocumentIndexer(settings, IngestionService(settings), embeddings, vectors, jobs)


IndexerDep = Annotated[DocumentIndexer, Depends(get_indexer)]


def get_retriever(embeddings: EmbeddingServiceDep, vectors: VectorsDep) -> SemanticRetriever:
    return SemanticRetriever(embeddings, vectors)


RetrieverDep = Annotated[SemanticRetriever, Depends(get_retriever)]

# Standard keys look like "AIza..." (39 chars); newer auth keys like "AQ.Ab..." (~53 chars).
GEMINI_KEY_RE = re.compile(r"^[A-Za-z0-9._-]{20,300}$")


def get_user_gemini_key(
    settings: SettingsDep,
    x_gemini_key: Annotated[str | None, Header(alias="X-Gemini-Key")] = None,
) -> str | None:
    """A user's own Gemini key for this request only. Never stored, logged or echoed back.

    Plain `str` on purpose: a pydantic constraint here would copy the value into 422 bodies.
    """
    key = (x_gemini_key or "").strip()
    if not key:
        return None
    if not settings.allow_user_api_keys:
        raise ValidationFailed("This server doesn't accept user-provided API keys.")
    if not GEMINI_KEY_RE.fullmatch(key):
        raise ValidationFailed("That doesn't look like a Gemini API key.")
    return key


UserGeminiKeyDep = Annotated[str | None, Depends(get_user_gemini_key)]

# factory(name=None, model=None, api_key=None) -> LLMProvider
LLMFactory = Callable[..., LLMProvider]


def get_llm_factory(settings: SettingsDep) -> LLMFactory:
    def factory(
        name: str | None = None, model: str | None = None, api_key: str | None = None
    ) -> LLMProvider:
        return create_provider(settings, name, model, api_key)

    return factory


LLMFactoryDep = Annotated[LLMFactory, Depends(get_llm_factory)]
