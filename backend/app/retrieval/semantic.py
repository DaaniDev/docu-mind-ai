"""Semantic (dense) retrieval over a session's FAISS index."""

import time
from dataclasses import dataclass, field

from app.embeddings.service import EmbeddingService
from app.vectorstore.faiss_store import ScoredChunk, VectorStoreManager


@dataclass
class RetrievalResult:
    hits: list[ScoredChunk] = field(default_factory=list)
    embed_ms: float = 0.0
    search_ms: float = 0.0
    index_empty: bool = False


class SemanticRetriever:
    def __init__(self, embeddings: EmbeddingService, vectors: VectorStoreManager) -> None:
        self.embeddings = embeddings
        self.vectors = vectors

    def retrieve(
        self,
        session_id: str,
        query: str,
        top_k: int,
        threshold: float,
        doc_ids: set[str] | None = None,
    ) -> RetrievalResult:
        store = self.vectors.get(session_id)
        if store.stats()[1] == 0:
            return RetrievalResult(index_empty=True)

        t0 = time.perf_counter()
        qvec = self.embeddings.embed([query]).vectors[0]
        t1 = time.perf_counter()
        hits = store.search(qvec, top_k, doc_ids=doc_ids, min_score=threshold)
        t2 = time.perf_counter()
        return RetrievalResult(hits=hits, embed_ms=(t1 - t0) * 1000, search_ms=(t2 - t1) * 1000)
