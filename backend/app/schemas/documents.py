from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.chunking.models import ChunkingConfig


class DocumentInfo(BaseModel):
    id: str
    filename: str
    file_type: Literal["pdf", "txt", "md"]
    size_bytes: int
    page_count: int
    char_count: int
    created_at: datetime
    chunk_count: int = 0
    chunking: ChunkingConfig | None = None
    # "indexing" while the background worker embeds the passages; then "ready" or "failed"
    status: Literal["indexing", "ready", "failed"] = "ready"
    progress: float = Field(default=1.0, ge=0.0, le=1.0)
    error: str | None = None
    # While indexing: documents (from any session) that will be processed before this one.
    queue_position: int = Field(default=0, ge=0)


class DocumentList(BaseModel):
    documents: list[DocumentInfo]
    max_files: int


class ChunkOut(BaseModel):
    id: str
    doc_id: str
    filename: str
    page: int | None
    chunk_index: int
    text: str
    start_char: int
    end_char: int
    strategy: str


class ChunkPreview(BaseModel):
    doc_id: str
    strategy: str
    chunk_size: int
    overlap: int
    total_chunks: int
    returned: int = Field(description="Chunks included (capped by `limit`)")
    chunks: list[ChunkOut]


class IndexStats(BaseModel):
    embedding_model: str
    dimension: int | None
    vector_count: int
    document_count: int
