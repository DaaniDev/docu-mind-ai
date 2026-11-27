import numpy as np
import pytest

from app.chunking.models import Chunk, ChunkingStrategy
from app.core.errors import IndexCorrupted, NotFound, ValidationFailed
from app.vectorstore.faiss_store import SessionVectorStore, VectorStoreManager
from tests.fakes import HashingEmbedder

emb = HashingEmbedder()

DOCS = {
    "doc1": ["Python is a programming language used for data science.", "Snakes are reptiles."],
    "doc2": [
        "FAISS performs fast similarity search over dense vectors.",
        "Cooking pasta takes ten minutes.",
    ],
}


def make_chunks(doc_id: str, texts: list[str]) -> list[Chunk]:
    return [
        Chunk(
            id=f"{doc_id}:{i}",
            doc_id=doc_id,
            filename=f"{doc_id}.txt",
            page=None,
            chunk_index=i,
            text=t,
            start_char=0,
            end_char=len(t),
            strategy=ChunkingStrategy.FIXED,
        )
        for i, t in enumerate(texts)
    ]


@pytest.fixture
def store(tmp_path) -> SessionVectorStore:
    s = SessionVectorStore(tmp_path / "s1", emb.model_name)
    for doc_id, texts in DOCS.items():
        s.add(make_chunks(doc_id, texts), emb.embed(texts))
    return s


def top(store, query, **kw):
    return store.search(emb.embed([query])[0], **kw)


def test_semantic_top_hit(store):
    hits = top(store, "similarity search with dense vectors", k=2)
    assert hits[0].chunk.id == "doc2:0"
    assert hits[0].score >= hits[1].score
    assert 0.0 < hits[0].score <= 1.0001


def test_k_larger_than_index_and_empty_store(store, tmp_path):
    assert len(top(store, "anything", k=100)) == 4
    empty = SessionVectorStore(tmp_path / "empty", emb.model_name)
    assert top(empty, "anything", k=3) == []


def test_min_score_filters(store):
    hits = top(store, "similarity search with dense vectors", k=4, min_score=0.5)
    assert [h.chunk.id for h in hits] == ["doc2:0"]


def test_filter_by_document(store):
    hits = top(store, "similarity search with dense vectors", k=4, doc_ids={"doc1"})
    assert {h.chunk.doc_id for h in hits} == {"doc1"}
    assert len(hits) == 2
    assert top(store, "x", k=3, doc_ids={"missing"}) == []


def test_persistence_roundtrip(store, tmp_path):
    reloaded = SessionVectorStore(tmp_path / "s1", emb.model_name)
    a = top(store, "programming language", k=3)
    b = top(reloaded, "programming language", k=3)
    assert [h.chunk.id for h in a] == [h.chunk.id for h in b]
    assert [round(h.score, 5) for h in a] == [round(h.score, 5) for h in b]
    assert reloaded.stats() == (128, 4, 2)


def test_delete_document_only_removes_that_document(store, tmp_path):
    assert store.delete_document("doc2") == 2
    assert store.stats() == (128, 2, 1)
    assert {h.chunk.doc_id for h in top(store, "similarity search", k=10)} == {"doc1"}
    reloaded = SessionVectorStore(tmp_path / "s1", emb.model_name)
    assert reloaded.stats() == (128, 2, 1)
    assert store.delete_document("doc2") == 0


def test_delete_everything_then_reuse(store, tmp_path):
    store.delete_document("doc1")
    store.delete_document("doc2")
    assert top(store, "anything", k=3) == []
    reloaded = SessionVectorStore(tmp_path / "s1", emb.model_name)
    assert reloaded.stats()[1] == 0
    reloaded.add(make_chunks("doc3", ["fresh start"]), emb.embed(["fresh start"]))
    assert top(reloaded, "fresh start", k=1)[0].chunk.id == "doc3:0"


def test_ids_are_not_reused_after_delete(store):
    store.delete_document("doc1")
    store.add(make_chunks("doc4", ["new chunk text"]), emb.embed(["new chunk text"]))
    ids = {h.chunk.id for h in top(store, "text", k=10)}
    assert "doc4:0" in ids and len(ids) == 3


def test_model_mismatch_is_rejected(store, tmp_path):
    with pytest.raises(IndexCorrupted):
        SessionVectorStore(tmp_path / "s1", "another/model")


def test_dimension_mismatch_and_count_mismatch(store):
    with pytest.raises(ValidationFailed):
        store.add(make_chunks("d", ["x"]), np.ones((1, 7), dtype=np.float32))
    with pytest.raises(ValidationFailed):
        store.add(make_chunks("d", ["x", "y"]), emb.embed(["x"]))


def test_out_of_sync_files_detected(store, tmp_path):
    (tmp_path / "s1" / "index.faiss").unlink()
    with pytest.raises(Exception):  # noqa: B017 - faiss raises RuntimeError for missing file
        SessionVectorStore(tmp_path / "s1", emb.model_name)


def test_manager_isolates_sessions_and_validates_ids(tmp_path):
    mgr = VectorStoreManager(tmp_path, emb.model_name)
    a, b = mgr.get("session-aaaaaaaa"), mgr.get("session-bbbbbbbb")
    a.add(make_chunks("d", ["only in a"]), emb.embed(["only in a"]))
    assert mgr.get("session-aaaaaaaa") is a
    assert top(b, "only in a", k=3) == []
    with pytest.raises(NotFound):
        mgr.get("../escape")
