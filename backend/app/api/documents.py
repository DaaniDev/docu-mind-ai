from typing import Annotated

from fastapi import APIRouter, Form, Query, Response, UploadFile

from app.api.deps import IndexerDep, IngestionDep, SessionDep, SettingsDep
from app.chunking.chunker import chunk_pages
from app.chunking.models import ChunkingConfig, ChunkingStrategy
from app.core.config import Settings
from app.core.errors import ValidationFailed
from app.schemas.documents import ChunkOut, ChunkPreview, DocumentInfo, DocumentList

router = APIRouter(prefix="/documents", tags=["documents"])


def build_chunking_config(
    settings: Settings,
    strategy: ChunkingStrategy | None,
    chunk_size: int | None,
    overlap: int | None,
) -> ChunkingConfig:
    try:
        return ChunkingConfig(
            strategy=strategy or settings.default_chunk_strategy,
            chunk_size=chunk_size or settings.default_chunk_size,
            overlap=settings.default_chunk_overlap if overlap is None else overlap,
        )
    except ValueError as exc:
        raise ValidationFailed(str(exc)) from exc


@router.post(
    "",
    response_model=DocumentInfo,
    status_code=201,
    responses={202: {"model": DocumentInfo, "description": "Accepted; indexing in background"}},
)
def upload_document(
    file: UploadFile,
    session_id: SessionDep,
    indexer: IndexerDep,
    settings: SettingsDep,
    response: Response,
    strategy: Annotated[ChunkingStrategy | None, Form()] = None,
    chunk_size: Annotated[int | None, Form(ge=100, le=4000)] = None,
    overlap: Annotated[int | None, Form(ge=0)] = None,
) -> DocumentInfo:
    """Upload a document. It is validated and parsed right away; embedding then runs in the
    background (202, `status: "indexing"`) unless background indexing is off (201, ready).
    Poll `GET /api/documents` for progress. Chunking options are optional form fields."""
    config = build_chunking_config(settings, strategy, chunk_size, overlap)
    info = indexer.upload(session_id, file.filename or "document", file.file, config)
    if info.status == "indexing":
        response.status_code = 202
    return info


@router.get("", response_model=DocumentList)
def list_documents(
    session_id: SessionDep, indexer: IndexerDep, settings: SettingsDep
) -> DocumentList:
    return DocumentList(
        documents=indexer.list(session_id), max_files=settings.max_files_per_session
    )


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: str, session_id: SessionDep, indexer: IndexerDep) -> Response:
    indexer.delete(session_id, doc_id)
    return Response(status_code=204)


@router.get("/{doc_id}/chunks", response_model=ChunkPreview)
def preview_chunks(
    doc_id: str,
    session_id: SessionDep,
    svc: IngestionDep,
    settings: SettingsDep,
    strategy: ChunkingStrategy | None = None,
    chunk_size: Annotated[int | None, Query(ge=100, le=4000)] = None,
    overlap: Annotated[int | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ChunkPreview:
    """Preview how a document would be chunked (does not touch the vector index)."""
    config = build_chunking_config(settings, strategy, chunk_size, overlap)
    info = svc.store.get(session_id, doc_id)
    pages = svc.store.load_pages(session_id, doc_id)
    chunks = chunk_pages(pages, info.id, info.filename, config)
    return ChunkPreview(
        doc_id=info.id,
        strategy=config.strategy.value,
        chunk_size=config.chunk_size,
        overlap=config.overlap,
        total_chunks=len(chunks),
        returned=min(limit, len(chunks)),
        chunks=[ChunkOut(**c.model_dump(mode="json")) for c in chunks[:limit]],
    )
