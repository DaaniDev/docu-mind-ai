"""Orchestrates ingestion, chunking, embedding and indexing, with rollback on failure.

The upload request only checks the file and saves it. Parsing, the page and text limits and
embedding then run in a background worker that reports progress, so no step depends on a
proxy's request timeout. Text limits are checked before any embedding starts. With
background indexing off (tests), the same steps run inline and errors are HTTP errors.
"""

import contextlib
import logging
from typing import BinaryIO

import numpy as np

from app.chunking.chunker import chunk_pages, count_chunks
from app.chunking.models import ChunkingConfig
from app.core.config import Settings
from app.core.errors import AppError, NotFound, PayloadTooLarge, QuotaExceeded, ValidationFailed
from app.core.memory import release_memory
from app.embeddings.service import EmbeddingService
from app.ingestion.service import IngestionService
from app.pipeline.jobs import Cancelled, IndexingJobs, Progress
from app.schemas.documents import DocumentInfo
from app.vectorstore.faiss_store import VectorStoreManager

logger = logging.getLogger(__name__)

EMBED_STEP = 256  # passages embedded between progress updates and cancellation checks
PASSAGES_PER_PAGE = 5  # a typical report page at the default 800-character passages
RESTARTED = "Indexing stopped because the server restarted. Remove the file and upload it again."


class DocumentIndexer:
    def __init__(
        self,
        settings: Settings,
        ingestion: IngestionService,
        embeddings: EmbeddingService,
        vectors: VectorStoreManager,
        jobs: IndexingJobs,
    ) -> None:
        self.settings = settings
        self.ingestion = ingestion
        self.embeddings = embeddings
        self.vectors = vectors
        self.jobs = jobs

    @property
    def store(self):  # noqa: ANN201 - DocumentStore
        return self.ingestion.store

    # ---- upload
    def upload(
        self, session_id: str, filename: str, stream: BinaryIO, config: ChunkingConfig
    ) -> DocumentInfo:
        info = self.ingestion.receive(session_id, filename, stream)
        info = info.model_copy(update={"chunking": config})
        self.store.update(session_id, info)

        if self.settings.background_indexing:
            self.jobs.submit(
                info.id,
                lambda progress, cancelled: self._process(
                    session_id, info, config, progress, cancelled
                ),
                lambda exc: self._record_failure(session_id, info, exc),
            )
            return info

        try:
            self._process(session_id, info, config, lambda _p: None, lambda: False)
        except Exception:
            self.store.delete(session_id, info.id)
            raise
        return self.store.get(session_id, info.id)

    def _process(
        self,
        session_id: str,
        info: DocumentInfo,
        config: ChunkingConfig,
        progress: Progress,
        cancelled: Cancelled,
    ) -> None:
        """Parse, check the text limits, then embed. Runs in the background worker."""
        info, pages = self.ingestion.parse(session_id, info)
        if cancelled():
            return
        passages = count_chunks(pages, config)
        del pages
        if not passages:
            raise ValidationFailed("The document produced no text chunks.")
        self._check_limits(session_id, info, passages)
        info = info.model_copy(update={"chunk_count": passages})
        self.store.update(session_id, info)
        self._index(session_id, info, config, progress, cancelled)

    def _check_limits(self, session_id: str, info: DocumentInfo, passages: int) -> None:
        s = self.settings
        if passages > s.max_passages_per_document:
            raise PayloadTooLarge(
                f"{info.filename} has too much text: {passages:,} passages, and the limit is "
                f"{s.max_passages_per_document:,} (roughly "
                f"{s.max_passages_per_document // PASSAGES_PER_PAGE:,} pages). "
                "Split it into smaller files."
            )
        used = sum(
            d.chunk_count
            for d in self.store.list_all(session_id)
            if d.id != info.id and d.status != "failed"
        )
        if used + passages > s.max_passages_per_session:
            raise QuotaExceeded(
                f"Adding {info.filename} ({passages:,} passages) would go over this session's "
                f"limit of {s.max_passages_per_session:,} passages. Remove a document first."
            )

    # ---- the indexing job (background worker, or inline when background indexing is off)
    def _index(
        self,
        session_id: str,
        info: DocumentInfo,
        config: ChunkingConfig,
        progress: Progress,
        cancelled: Cancelled,
    ) -> None:
        try:
            pages = self.store.load_pages(session_id, info.id)
            chunks = chunk_pages(pages, info.id, info.filename, config)
            del pages
            parts: list[np.ndarray] = []
            hits = misses = 0
            seconds = 0.0
            for start in range(0, len(chunks), EMBED_STEP):
                if cancelled():
                    return
                result = self.embeddings.embed([c.text for c in chunks[start : start + EMBED_STEP]])
                parts.append(result.vectors)
                hits, misses = hits + result.cache_hits, misses + result.cache_misses
                seconds += result.seconds
                progress(min(start + EMBED_STEP, len(chunks)) / len(chunks))
            vectors = np.vstack(parts)
            del parts

            with self.vectors.pinned(session_id) as store:
                if cancelled():
                    return
                store.add(chunks, vectors)
            try:
                self.store.update(
                    session_id,
                    info.model_copy(update={"status": "ready", "progress": 1.0, "error": None}),
                )
            except NotFound:  # deleted while it was being indexed
                with self.vectors.pinned(session_id) as store:
                    store.delete_document(info.id)
                return
            logger.info(
                "Indexed %s: %d chunks (cache hits=%d, misses=%d, %.2fs)",
                info.filename,
                len(chunks),
                hits,
                misses,
                seconds,
            )
        except Exception:
            logger.exception("Indexing failed for %s; rolling back", info.filename)
            with self.vectors.pinned(session_id) as store:
                store.delete_document(info.id)
            raise
        finally:
            release_memory()

    def _record_failure(self, session_id: str, info: DocumentInfo, exc: Exception) -> None:
        message = exc.message if isinstance(exc, AppError) else "Indexing failed unexpectedly."
        with contextlib.suppress(NotFound):  # removed meanwhile
            current = self.store.get(session_id, info.id)  # keeps page counts if parsed
            self.store.update(
                session_id, current.model_copy(update={"status": "failed", "error": message})
            )

    # ---- listing and deletion
    def list(self, session_id: str) -> list[DocumentInfo]:
        docs = []
        for doc in self.store.list_all(session_id):
            if doc.status == "indexing":
                live = self.jobs.progress(doc.id)
                if live is None:  # no worker is handling it: the process restarted
                    doc = doc.model_copy(update={"status": "failed", "error": RESTARTED})
                    self.store.update(session_id, doc)
                else:
                    doc = doc.model_copy(
                        update={"progress": live, "queue_position": self.jobs.ahead(doc.id)}
                    )
            docs.append(doc)
        return docs

    def delete(self, session_id: str, doc_id: str) -> None:
        self.store.get(session_id, doc_id)  # 404 if it isn't this session's
        self.jobs.cancel(doc_id)
        with self.vectors.pinned(session_id) as store:
            store.delete_document(doc_id)
        self.store.delete(session_id, doc_id)
