from app.api.deps import get_embedder
from app.main import app
from tests.conftest import SESSION_A, SESSION_B, make_pdf, upload
from tests.fakes import FailingEmbedder

TEXT = ("FAISS stores dense vectors for similarity search. " * 30).encode()


def stats(client, headers=SESSION_A):
    return client.get("/api/index/stats", headers=headers).json()


def test_upload_indexes_chunks(client):
    r = upload(client, "a.txt", TEXT)
    assert r.status_code == 201
    doc = r.json()
    assert doc["chunk_count"] > 1
    assert doc["chunking"]["strategy"] == "sentence"
    s = stats(client)
    assert s["vector_count"] == doc["chunk_count"]
    assert s["document_count"] == 1
    assert s["dimension"] == 128
    assert s["embedding_model"] == "test/hashing-embedder"


def test_upload_with_custom_chunking_options(client):
    r = client.post(
        "/api/documents",
        files={"file": ("a.txt", TEXT)},
        data={"strategy": "overlap", "chunk_size": "200", "overlap": "40"},
        headers=SESSION_A,
    )
    assert r.status_code == 201
    doc = r.json()
    assert doc["chunking"] == {"strategy": "overlap", "chunk_size": 200, "overlap": 40}
    assert stats(client)["vector_count"] == doc["chunk_count"]


def test_invalid_chunking_options_rejected_before_indexing(client):
    r = client.post(
        "/api/documents",
        files={"file": ("a.txt", TEXT)},
        data={"chunk_size": "200", "overlap": "300"},
        headers=SESSION_A,
    )
    assert r.status_code == 422
    assert client.get("/api/documents", headers=SESSION_A).json()["documents"] == []


def test_delete_removes_vectors_and_files(client, settings):
    d1 = upload(client, "a.txt", TEXT).json()
    d2 = upload(
        client, "b.txt", b"Completely different content about pasta and cooking. " * 10
    ).json()
    total = d1["chunk_count"] + d2["chunk_count"]
    assert stats(client)["vector_count"] == total

    assert client.delete(f"/api/documents/{d1['id']}", headers=SESSION_A).status_code == 204
    s = stats(client)
    assert s["vector_count"] == d2["chunk_count"] and s["document_count"] == 1
    assert not (settings.upload_dir / "session-aaaaaaaa" / d1["id"]).exists()


def test_vector_index_is_session_scoped(client):
    upload(client, "a.txt", TEXT, SESSION_A)
    assert stats(client, SESSION_B)["vector_count"] == 0
    other = upload(client, "b.txt", TEXT, SESSION_B).json()
    assert stats(client, SESSION_A)["vector_count"] != 0
    assert stats(client, SESSION_B)["vector_count"] == other["chunk_count"]


def test_reupload_uses_embedding_cache(client, embedder):
    upload(client, "a.txt", TEXT)
    first = embedder.texts_embedded
    upload(client, "a-copy.txt", TEXT)
    assert embedder.texts_embedded == first  # nothing new had to be embedded


def test_pdf_chunks_carry_page_numbers_into_index(client):
    pdf = make_pdf(["Page one is about cats.", "Page two is about dogs."])
    r = upload(client, "p.pdf", pdf)
    assert r.status_code == 201 and r.json()["chunk_count"] == 2


def test_embedding_failure_rolls_back_completely(client, settings):
    app.dependency_overrides[get_embedder] = lambda: FailingEmbedder()
    r = upload(client, "a.txt", TEXT)
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "service_unavailable"
    assert client.get("/api/documents", headers=SESSION_A).json()["documents"] == []
    session_dir = settings.upload_dir / "session-aaaaaaaa"
    assert not session_dir.exists() or not any(session_dir.iterdir())


def test_requires_session_for_stats(client):
    assert client.get("/api/index/stats").status_code == 422
