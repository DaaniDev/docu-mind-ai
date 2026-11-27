"""Filesystem-backed document store, scoped per session.

Layout: <root>/<session_id>/<doc_id>/{original.<ext>, meta.json, pages.json}
"""

import json
import re
import shutil
import threading
from pathlib import Path
from typing import BinaryIO

from app.core.errors import NotFound, PayloadTooLarge
from app.core.session import SESSION_ID_RE
from app.ingestion.models import PageText
from app.schemas.documents import DocumentInfo

_DOC_ID_RE = re.compile(r"^[a-f0-9]{32}$")
_COPY_CHUNK = 1024 * 1024


class DocumentStore:
    # The background worker writes metadata while requests read, update and delete it.
    # One lock for all instances keeps a delete from racing a write (on Windows an open
    # file cannot be removed) and keeps readers from seeing half-written JSON.
    _lock = threading.RLock()

    def __init__(self, root: Path) -> None:
        self.root = root

    def _session_dir(self, session_id: str) -> Path:
        if not SESSION_ID_RE.fullmatch(session_id):  # defence in depth
            raise NotFound("Unknown session.")
        return self.root / session_id

    def _doc_dir(self, session_id: str, doc_id: str) -> Path:
        if not _DOC_ID_RE.fullmatch(doc_id):
            raise NotFound("Document not found.")
        return self._session_dir(session_id) / doc_id

    def save_original(
        self, session_id: str, doc_id: str, file_type: str, stream: BinaryIO, limit: int
    ) -> tuple[Path, int]:
        """Copy an upload to disk 1 MB at a time, so it is never held in memory whole.
        Raises PayloadTooLarge past `limit` bytes. Returns (path, size)."""
        doc_dir = self._doc_dir(session_id, doc_id)
        doc_dir.mkdir(parents=True, exist_ok=False)
        path = doc_dir / f"original.{file_type}"
        size = 0
        try:
            with path.open("wb") as out:
                while piece := stream.read(_COPY_CHUNK):
                    size += len(piece)
                    if size > limit:
                        raise PayloadTooLarge(
                            f"File exceeds the {limit // (1024 * 1024)} MB limit."
                        )
                    out.write(piece)
        except Exception:
            shutil.rmtree(doc_dir, ignore_errors=True)
            raise
        return path, size

    def write_meta(self, session_id: str, info: DocumentInfo) -> None:
        """Make an uploaded document visible (it may not be parsed yet)."""
        with self._lock:
            meta = self._doc_dir(session_id, info.id) / "meta.json"
            meta.write_text(info.model_dump_json(), encoding="utf-8")

    def original_path(self, session_id: str, info: DocumentInfo) -> Path:
        return self._doc_dir(session_id, info.id) / f"original.{info.file_type}"

    def save_pages(self, session_id: str, info: DocumentInfo, pages: list[PageText]) -> None:
        """Write the extracted pages (streamed, one page at a time) and updated metadata."""
        doc_dir = self._doc_dir(session_id, info.id)
        with self._lock:
            if not (doc_dir / "meta.json").is_file():
                raise NotFound("Document not found.")  # removed while it was being parsed
            with (doc_dir / "pages.json").open("w", encoding="utf-8") as f:
                f.write("[")
                for n, page in enumerate(pages):
                    f.write(("," if n else "") + page.model_dump_json())
                f.write("]")
            (doc_dir / "meta.json").write_text(info.model_dump_json(), encoding="utf-8")

    def discard(self, session_id: str, doc_id: str) -> None:
        """Remove a document directory whether or not it was finished."""
        with self._lock:
            shutil.rmtree(self._doc_dir(session_id, doc_id), ignore_errors=True)

    def list_all(self, session_id: str) -> list[DocumentInfo]:
        sdir = self._session_dir(session_id)
        with self._lock:
            if not sdir.exists():
                return []
            docs = [
                DocumentInfo.model_validate_json((d / "meta.json").read_text(encoding="utf-8"))
                for d in sdir.iterdir()
                if (d / "meta.json").is_file()
            ]
        return sorted(docs, key=lambda d: d.created_at)

    def update(self, session_id: str, info: DocumentInfo) -> None:
        with self._lock:
            self.get(session_id, info.id)
            meta = self._doc_dir(session_id, info.id) / "meta.json"
            meta.write_text(info.model_dump_json(), encoding="utf-8")

    def count(self, session_id: str) -> int:
        return len(self.list_all(session_id))

    def get(self, session_id: str, doc_id: str) -> DocumentInfo:
        meta = self._doc_dir(session_id, doc_id) / "meta.json"
        with self._lock:
            if not meta.is_file():
                raise NotFound("Document not found.")
            return DocumentInfo.model_validate_json(meta.read_text(encoding="utf-8"))

    def load_pages(self, session_id: str, doc_id: str) -> list[PageText]:
        self.get(session_id, doc_id)
        raw = (self._doc_dir(session_id, doc_id) / "pages.json").read_text(encoding="utf-8")
        return [PageText.model_validate(p) for p in json.loads(raw)]

    def delete(self, session_id: str, doc_id: str) -> None:
        with self._lock:
            self.get(session_id, doc_id)
            shutil.rmtree(self._doc_dir(session_id, doc_id))
