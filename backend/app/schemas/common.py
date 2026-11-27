from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app: str
    version: str
    environment: Literal["local", "cloud"]


class ProviderStatus(BaseModel):
    name: Literal["ollama", "gemini"]
    configured: bool
    model: str


class RetrievalDefaults(BaseModel):
    top_k: int
    max_top_k: int
    threshold: float
    modes: list[Literal["semantic", "hybrid"]] = Field(
        description="Retrieval modes this server supports"
    )
    reranking: bool = Field(description="Whether cross-encoder reranking is available")


class ChunkingDefaults(BaseModel):
    strategy: Literal["fixed", "overlap", "sentence"]
    chunk_size: int
    overlap: int
    strategies: list[Literal["fixed", "overlap", "sentence"]]
    min_chunk_size: int
    max_chunk_size: int


class ConfigResponse(BaseModel):
    environment: Literal["local", "cloud"]
    default_provider: Literal["ollama", "gemini"]
    providers: list[ProviderStatus]
    model_selection: bool = Field(description="Whether clients may choose a model per request")
    user_api_keys: bool = Field(
        description="Whether users may send their own Gemini key (X-Gemini-Key header)"
    )
    max_upload_mb: int
    max_files_per_session: int
    allowed_extensions: list[str]
    max_pdf_pages: int
    max_passages_per_document: int
    retrieval: RetrievalDefaults
    chunking: ChunkingDefaults


class ProviderModels(BaseModel):
    provider: Literal["ollama", "gemini"]
    default_model: str
    models: list[str]
