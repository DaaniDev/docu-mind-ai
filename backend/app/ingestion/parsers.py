"""Text extraction for PDF, TXT and Markdown with page-number metadata."""

import io
import logging
import re
from pathlib import Path

from pypdf import PdfReader

from app.core.errors import AppError, PayloadTooLarge, ValidationFailed
from app.ingestion.models import PageText

logger = logging.getLogger(__name__)

_MULTI_BLANK = re.compile(r"\n{3,}")
_SPACES = re.compile(r"[ \t\u00a0]+")


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _MULTI_BLANK.sub("\n\n", text).strip()


def parse_pdf(source: Path | bytes, max_pages: int | None = None) -> list[PageText]:
    """Extract text page by page. Reading from a file and dropping pypdf's object cache after
    each page keeps memory near one page's worth: measured on a 60 MB image-heavy PDF,
    242 MB extra when parsed from memory, 63 MB this way, with identical text."""
    try:
        reader = PdfReader(source if isinstance(source, Path) else io.BytesIO(source))
        if reader.is_encrypted and reader.decrypt("") == 0:
            raise ValidationFailed("Password-protected PDFs are not supported.")
        if max_pages is not None and len(reader.pages) > max_pages:
            raise PayloadTooLarge(
                f"This PDF has {len(reader.pages):,} pages; the limit is {max_pages:,}. "
                "Split it into smaller files."
            )
        pages = []
        for i in range(len(reader.pages)):
            text = reader.pages[i].extract_text() or ""
            pages.append(PageText(page_number=i + 1, text=normalize_text(text)))
            reader.resolved_objects.clear()  # images and fonts are re-read only if needed
    except AppError:
        raise
    except Exception as exc:
        logger.warning("PDF parse failed: %s", exc)
        raise ValidationFailed("Could not read this PDF; the file may be corrupted.") from exc
    return pages


def decode_text(data: bytes) -> str:
    if b"\x00" in data[:8192]:
        raise ValidationFailed("File looks binary, not text.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def parse_text(data: bytes) -> list[PageText]:
    return [PageText(page_number=None, text=normalize_text(decode_text(data)))]


def parse_document(
    extension: str, source: Path | bytes, max_pdf_pages: int | None = None
) -> list[PageText]:
    """Parse from a saved file (or bytes, for tests and small inputs)."""
    if extension == ".pdf":
        head = source.open("rb").read(1024) if isinstance(source, Path) else source[:1024]
        if not head.lstrip().startswith(b"%PDF-"):
            raise ValidationFailed("File content is not a valid PDF.")
        pages = parse_pdf(source, max_pdf_pages)
    elif extension in (".txt", ".md"):
        pages = parse_text(source.read_bytes() if isinstance(source, Path) else source)
    else:  # pragma: no cover - guarded by the service
        raise ValidationFailed(f"Unsupported extension: {extension}")

    if not any(p.text for p in pages):
        raise ValidationFailed(
            "No extractable text found (scanned or image-only documents are not supported)."
        )
    return pages
