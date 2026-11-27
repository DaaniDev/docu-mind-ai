from typing import Annotated

from fastapi import APIRouter, Depends

from app.chunking.models import ChunkingStrategy
from app.core.config import Settings, get_settings
from app.schemas.chat import MAX_TOP_K
from app.schemas.common import (
    ChunkingDefaults,
    ConfigResponse,
    HealthResponse,
    ProviderStatus,
    RetrievalDefaults,
)

router = APIRouter(tags=["system"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/health", response_model=HealthResponse)
def health(settings: SettingsDep) -> HealthResponse:
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get("/config", response_model=ConfigResponse)
def public_config(settings: SettingsDep) -> ConfigResponse:
    """Non-secret runtime config for the frontend. Never returns API keys."""
    return ConfigResponse(
        environment=settings.environment,
        default_provider=settings.effective_default_provider,
        providers=[
            ProviderStatus(
                name="ollama",
                configured=settings.environment == "local",
                model=settings.ollama_model,
            ),
            ProviderStatus(
                name="gemini",
                configured=settings.server_gemini_key is not None,
                model=settings.gemini_model,
            ),
        ],
        model_selection=settings.model_selection_enabled,
        user_api_keys=settings.allow_user_api_keys,
        max_upload_mb=settings.max_upload_mb,
        max_files_per_session=settings.max_files_per_session,
        allowed_extensions=list(settings.allowed_extensions),
        max_pdf_pages=settings.max_pdf_pages,
        max_passages_per_document=settings.max_passages_per_document,
        retrieval=RetrievalDefaults(
            top_k=settings.default_top_k,
            max_top_k=MAX_TOP_K,
            threshold=settings.default_threshold,
            modes=["semantic"],  # hybrid (BM25 + RRF) is added in Phase 7
            reranking=False,
        ),
        chunking=ChunkingDefaults(
            strategy=settings.default_chunk_strategy,
            chunk_size=settings.default_chunk_size,
            overlap=settings.default_chunk_overlap,
            strategies=[s.value for s in ChunkingStrategy],
            min_chunk_size=100,
            max_chunk_size=4000,
        ),
    )
