"""Upload validation + ingestion orchestration."""

import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from app.core.config import Settings
from app.core.errors import QuotaExceeded, UnsupportedFileType, ValidationFailed
from app.core.memory import release_memory
from app.ingestion.models import PageText
from app.ingestion.parsers import parse_document
from app.ingestion.store import DocumentStore
from app.schemas.documents import DocumentInfo

logger = logging.getLogger(__name__)

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_filename(name: str) -> str:
    """Strip directories and control characters; never used as a storage path."""
    base = Path(name.replace("\\", "/")).name
    base = _CONTROL.sub("", base).strip()[:200]
    return base or "document"


class IngestionService:
    def __init__(self, settings: Settings, store: DocumentStore | None = None) -> None:
        self.settings = settings
        self.store = store or DocumentStore(settings.upload_dir)

    def receive(self, session_id: str, filename: str, stream: BinaryIO) -> DocumentInfo:
        """Fast checks, then save the upload to disk. Parsing happens later (parse())."""
        clean_name = sanitize_filename(filename)
        ext = Path(clean_name).suffix.lower()
        if ext not in self.settings.allowed_extensions:
            allowed = ", ".join(self.settings.allowed_extensions)
            raise UnsupportedFileType(f"Unsupported file type '{ext}'. Allowed: {allowed}.")

        if self.store.count(session_id) >= self.settings.max_files_per_session:
            raise QuotaExceeded(
                f"Limit of {self.settings.max_files_per_session} documents per session reached. "
                "Delete one to upload another."
            )

        doc_id = uuid.uuid4().hex
        _, size = self.store.save_original(
            session_id, doc_id, ext.lstrip("."), stream, self.settings.max_upload_bytes
        )
        if size == 0:
            self.store.discard(session_id, doc_id)
            raise ValidationFailed("The uploaded file is empty.")
        info = DocumentInfo(
            id=doc_id,
            filename=clean_name,
            file_type=ext.lstrip("."),  # type: ignore[arg-type]
            size_bytes=size,
            page_count=0,
            char_count=0,
            created_at=datetime.now(timezone.utc),
            status="indexing",
            progress=0.0,
        )
        self.store.write_meta(session_id, info)
        return info

    def parse(self, session_id: str, info: DocumentInfo) -> tuple[DocumentInfo, list[PageText]]:
        """Extract text from the saved file and store the pages."""
        try:
            pages = parse_document(
                f".{info.file_type}",
                self.store.original_path(session_id, info),
                self.settings.max_pdf_pages,
            )
        finally:
            release_memory()
        info = info.model_copy(
            update={"page_count": len(pages), "char_count": sum(len(p.text) for p in pages)}
        )
        self.store.save_pages(session_id, info, pages)
        logger.info(
            "Ingested %s (%d pages, %d chars)", info.filename, info.page_count, info.char_count
        )
        return info, pages
