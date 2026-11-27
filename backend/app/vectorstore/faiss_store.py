"""Per-session FAISS vector store with persistence and per-document deletion.

Vectors are L2-normalised, so the inner-product index returns cosine similarity.
Chunk metadata lives in a JSON sidecar; FAISS ids map to chunks.
"""

import json
import logging
import os
import threading
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np

from app.chunking.models import Chunk
from app.core.errors import IndexCorrupted, NotFound, ValidationFailed
from app.core.session import SESSION_ID_RE

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScoredChunk:
    chunk: Chunk
    score: float


class SessionVectorStore:
    def __init__(self, directory: Path, model_name: str) -> None:
        self.directory = directory
        self.model_name = model_name
        self._lock = threading.RLock()
        self._index: faiss.Index | None = None
        self._chunks: dict[int, Chunk] = {}
        self._next_id = 0
        self._load()

    # ---- persistence
    @property
    def _index_path(self) -> Path:
        return self.directory / "index.faiss"

    @property
    def _meta_path(self) -> Path:
        return self.directory / "chunks.json"

    def _load(self) -> None:
        if not self._meta_path.exists():
            return
        meta = json.loads(self._meta_path.read_text(encoding="utf-8"))
        if meta["model"] != self.model_name:
            raise IndexCorrupted(
                f"Index was built with '{meta['model']}' but '{self.model_name}' is configured; "
                "delete and re-upload your documents."
            )
        self._chunks = {int(c["fid"]): Chunk.model_validate(c["chunk"]) for c in meta["chunks"]}
        self._next_id = int(meta["next_id"])
        if self._chunks:
            self._index = faiss.read_index(str(self._index_path))
            if self._index.ntotal != len(self._chunks):
                raise IndexCorrupted("Vector index and chunk metadata are out of sync.")

    def _persist(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        if self._index is not None and self._chunks:
            tmp = self._index_path.with_suffix(".faiss.tmp")
            faiss.write_index(self._index, str(tmp))
            os.replace(tmp, self._index_path)
        elif self._index_path.exists():
            self._index_path.unlink()
        # Written item by item: building one big string would briefly hold a second copy of
        # every passage in memory. Same JSON format as before, so existing indexes still load.
        tmp_meta = self._meta_path.with_suffix(".json.tmp")
        with tmp_meta.open("w", encoding="utf-8") as f:
            f.write(f'{{"model": {json.dumps(self.model_name)}, "next_id": {self._next_id}, ')
            f.write('"chunks": [')
            for n, (fid, chunk) in enumerate(self._chunks.items()):
                if n:
                    f.write(", ")
                f.write(f'{{"fid": {fid}, "chunk": {chunk.model_dump_json()}}}')
            f.write("]}")
        os.replace(tmp_meta, self._meta_path)

    # ---- mutation
    def add(self, chunks: list[Chunk], vectors: np.ndarray) -> None:
        if len(chunks) != vectors.shape[0]:
            raise ValidationFailed("Number of chunks and vectors differ.")
        if not chunks:
            return
        vectors = np.ascontiguousarray(vectors, dtype=np.float32)
        with self._lock:
            if self._index is None:
                self._index = faiss.IndexIDMap2(faiss.IndexFlatIP(vectors.shape[1]))
            elif vectors.shape[1] != self._index.d:
                raise ValidationFailed(
                    f"Vector dimension {vectors.shape[1]} does not match index ({self._index.d})."
                )
            ids = np.arange(self._next_id, self._next_id + len(chunks), dtype=np.int64)
            self._index.add_with_ids(vectors, ids)
            for fid, chunk in zip(ids.tolist(), chunks, strict=True):
                self._chunks[fid] = chunk
            self._next_id += len(chunks)
            self._persist()

    def delete_document(self, doc_id: str) -> int:
        with self._lock:
            ids = [fid for fid, c in self._chunks.items() if c.doc_id == doc_id]
            if not ids:
                return 0
            assert self._index is not None
            self._index.remove_ids(np.array(ids, dtype=np.int64))
            for fid in ids:
                del self._chunks[fid]
            self._persist()
            return len(ids)

    # ---- queries
    def search(
        self,
        query: np.ndarray,
        k: int,
        doc_ids: set[str] | None = None,
        min_score: float | None = None,
    ) -> list[ScoredChunk]:
        with self._lock:
            if self._index is None or not self._chunks or k < 1:
                return []
            q = np.ascontiguousarray(query.reshape(1, -1), dtype=np.float32)
            params = None
            if doc_ids is not None:
                allowed = np.array(
                    [fid for fid, c in self._chunks.items() if c.doc_id in doc_ids], dtype=np.int64
                )
                if allowed.size == 0:
                    return []
                selector = faiss.IDSelectorBatch(allowed)
                params = faiss.SearchParameters()
                params.sel = selector
            scores, ids = self._index.search(q, min(k, self._index.ntotal), params=params)
            results = [
                ScoredChunk(self._chunks[int(fid)], float(score))
                for score, fid in zip(scores[0], ids[0], strict=True)
                if fid != -1 and (min_score is None or score >= min_score)
            ]
            return results

    def chunks(self, doc_ids: set[str] | None = None) -> list[Chunk]:
        """All chunks (used later for BM25 keyword indexing)."""
        with self._lock:
            return [c for c in self._chunks.values() if doc_ids is None or c.doc_id in doc_ids]

    @property
    def passage_count(self) -> int:
        return len(self._chunks)

    def stats(self) -> tuple[int | None, int, int]:
        """(dimension, vector_count, document_count)"""
        with self._lock:
            dim = self._index.d if self._index is not None else None
            return dim, len(self._chunks), len({c.doc_id for c in self._chunks.values()})


class VectorStoreManager:
    """Registry of per-session stores (one directory per session).

    Keeps at most `max_passages` passages in memory across sessions: beyond that, the least
    recently used sessions are unloaded and reload from disk on their next request. Stores
    being written to are pinned and never unloaded mid-write.
    """

    def __init__(self, root: Path, model_name: str, max_passages: int | None = None) -> None:
        self.root = root
        self.model_name = model_name
        self.max_passages = max_passages
        self._stores: OrderedDict[str, SessionVectorStore] = OrderedDict()
        self._pins: dict[str, int] = {}
        self._lock = threading.Lock()

    def get(self, session_id: str) -> SessionVectorStore:
        if not SESSION_ID_RE.fullmatch(session_id):
            raise NotFound("Unknown session.")
        with self._lock:
            store = self._stores.get(session_id)
            if store is None:
                store = SessionVectorStore(self.root / session_id, self.model_name)
                self._stores[session_id] = store
            self._stores.move_to_end(session_id)
            self._evict(keep=session_id)
            return store

    @contextmanager
    def pinned(self, session_id: str) -> Iterator[SessionVectorStore]:
        """Use a store for writing; it can't be unloaded until the block ends."""
        with self._lock:
            self._pins[session_id] = self._pins.get(session_id, 0) + 1
        try:
            yield self.get(session_id)
        finally:
            with self._lock:
                self._pins[session_id] -= 1
                if not self._pins[session_id]:
                    del self._pins[session_id]
                self._evict(keep=session_id)  # the write may have pushed memory over budget

    @property
    def loaded_sessions(self) -> list[str]:
        with self._lock:
            return list(self._stores)

    def _evict(self, keep: str) -> None:
        if self.max_passages is None:
            return
        total = sum(s.passage_count for s in self._stores.values())
        for sid in list(self._stores):
            if total <= self.max_passages:
                break
            if sid == keep or sid in self._pins:
                continue
            total -= self._stores.pop(sid).passage_count
            logger.info("Unloaded idle session index %s from memory", sid[:8])
