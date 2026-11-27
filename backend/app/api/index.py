from fastapi import APIRouter

from app.api.deps import SessionDep, VectorsDep
from app.schemas.documents import IndexStats

router = APIRouter(prefix="/index", tags=["index"])


@router.get("/stats", response_model=IndexStats)
def index_stats(session_id: SessionDep, vectors: VectorsDep) -> IndexStats:
    dim, n_vectors, n_docs = vectors.get(session_id).stats()
    return IndexStats(
        embedding_model=vectors.model_name,
        dimension=dim,
        vector_count=n_vectors,
        document_count=n_docs,
    )
