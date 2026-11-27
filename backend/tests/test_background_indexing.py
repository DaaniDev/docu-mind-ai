"""Background indexing, text limits, and keeping memory bounded across sessions."""

import threading

import pytest

from app.api.deps import get_embedder, get_jobs
from app.core.errors import ServiceUnavailable
from app.main import app
from app.pipeline.indexer import RESTARTED
from app.pipeline.jobs import IndexingJobs
from app.vectorstore.faiss_store import VectorStoreManager
from tests.conftest import SESSION_A, make_pdf, upload
from tests.fakes import HashingEmbedder
from tests.test_vectorstore import emb, make_chunks

SAMPLE = "Retrieval augmented generation combines search with language models. " * 40


class GatedEmbedder(HashingEmbedder):
    """Blocks inside embed() until the test opens the gate."""

    def __init__(self) -> None:
        super().__init__()
        self.entered = threading.Event()
        self.gate = threading.Event()

    def embed(self, texts):
        self.entered.set()
        assert self.gate.wait(10), "test never opened the gate"
        return super().embed(texts)


class BrokenEmbedder(HashingEmbedder):
    def embed(self, texts):
        raise ServiceUnavailable("Could not download the embedding model.")


def docs(client):
    return client.get("/api/documents", headers=SESSION_A).json()["documents"]


@pytest.fixture
def background(settings):
    settings.background_indexing = True
    yield get_jobs()
    get_jobs().wait()  # never leave a job writing into a deleted temp dir


def use(embedder):
    app.dependency_overrides[get_embedder] = lambda: embedder
    return embedder


# ---------- background indexing
def test_upload_is_accepted_then_becomes_searchable(client, background):
    r = upload(client, "a.txt", SAMPLE.encode())
    assert r.status_code == 202
    # Accepted as soon as the file is saved; parsing and embedding happen in the background.
    assert r.json()["status"] == "indexing" and r.json()["chunk_count"] == 0
    background.wait()
    [doc] = docs(client)
    assert doc["status"] == "ready" and doc["progress"] == 1.0 and doc["error"] is None
    assert doc["chunk_count"] > 0 and doc["page_count"] == 1
    hits = client.post("/api/search", json={"query": "retrieval search"}, headers=SESSION_A)
    assert hits.status_code == 200 and hits.json()["hits"]


def test_progress_is_reported_while_indexing(client, background):
    e = use(GatedEmbedder())
    upload(client, "a.txt", SAMPLE.encode())
    assert e.entered.wait(5)
    [doc] = docs(client)
    assert doc["status"] == "indexing" and doc["progress"] == 0.0
    e.gate.set()
    background.wait()
    assert docs(client)[0]["status"] == "ready"


def test_a_waiting_document_reports_how_many_are_ahead(client, background):
    e = use(GatedEmbedder())
    upload(client, "first.txt", SAMPLE.encode())
    assert e.entered.wait(5)
    upload(client, "second.txt", SAMPLE.encode())
    by_name = {d["filename"]: d for d in docs(client)}
    assert by_name["first.txt"]["queue_position"] == 0
    assert by_name["second.txt"]["queue_position"] == 1
    e.gate.set()
    background.wait()
    assert all(d["status"] == "ready" and d["queue_position"] == 0 for d in docs(client))


def test_deleting_a_document_mid_indexing_cancels_it(client, background):
    e = use(GatedEmbedder())
    doc_id = upload(client, "a.txt", SAMPLE.encode()).json()["id"]
    assert e.entered.wait(5)
    assert client.delete(f"/api/documents/{doc_id}", headers=SESSION_A).status_code == 204
    e.gate.set()
    background.wait()
    assert docs(client) == []
    stats = client.get("/api/index/stats", headers=SESSION_A).json()
    assert stats["vector_count"] == 0


def test_a_failed_job_is_reported_on_the_document(client, background):
    use(BrokenEmbedder())
    upload(client, "a.txt", SAMPLE.encode())
    background.wait()
    [doc] = docs(client)
    assert doc["status"] == "failed"
    assert doc["error"] == "Could not download the embedding model."


def test_a_job_lost_in_a_restart_is_reported_as_failed(client, background):
    e = use(GatedEmbedder())
    upload(client, "a.txt", SAMPLE.encode())
    assert e.entered.wait(5)
    app.dependency_overrides[get_jobs] = IndexingJobs  # a fresh process knows no jobs
    try:
        [doc] = docs(client)
        assert doc["status"] == "failed" and doc["error"] == RESTARTED
    finally:
        del app.dependency_overrides[get_jobs]
        e.gate.set()


def test_parse_errors_in_the_background_are_reported_on_the_document(client, background):
    upload(client, "broken.pdf", b"%PDF-1.4 this is not really a pdf")
    background.wait()
    [doc] = docs(client)
    assert doc["status"] == "failed"
    assert doc["error"] == "Could not read this PDF; the file may be corrupted."


def test_limits_checked_in_the_background_are_reported(client, settings, background):
    settings.max_pdf_pages = 2
    upload(client, "long.pdf", make_pdf(["one", "two", "three"]))
    background.wait()
    [doc] = docs(client)
    assert doc["status"] == "failed"
    assert doc["error"].startswith("This PDF has 3 pages; the limit is 2.")
    stats = client.get("/api/index/stats", headers=SESSION_A).json()
    assert stats["vector_count"] == 0


def test_cancelled_jobs_do_not_count_as_ahead():
    jobs = IndexingJobs()
    gate = threading.Event()
    jobs.submit("a", lambda progress, cancelled: gate.wait(5), lambda exc: None)
    jobs.submit("b", lambda progress, cancelled: None, lambda exc: None)
    jobs.submit("c", lambda progress, cancelled: None, lambda exc: None)
    assert jobs.ahead("c") == 2
    jobs.cancel("b")
    assert jobs.ahead("c") == 1
    gate.set()
    jobs.wait()
    assert jobs.ahead("c") == 0


def test_job_worker_tracks_and_clears_progress():
    jobs = IndexingJobs()
    started, release = threading.Event(), threading.Event()

    def run(progress, cancelled):
        progress(0.5)
        started.set()
        release.wait(5)

    jobs.submit("job-1", run, lambda exc: None)
    assert started.wait(5) and jobs.progress("job-1") == 0.5
    release.set()
    jobs.wait()
    assert jobs.progress("job-1") is None


# ---------- limits
def test_too_much_text_in_one_document_is_rejected_up_front(client, settings):
    settings.max_passages_per_document = 2
    r = upload(client, "big.txt", SAMPLE.encode())
    assert r.status_code == 413
    assert "too much text" in r.json()["error"]["message"]
    assert docs(client) == []


def test_session_passage_budget(client, settings):
    first = upload(client, "a.txt", SAMPLE.encode()).json()
    settings.max_passages_per_session = first["chunk_count"] + 1
    r = upload(client, "b.txt", SAMPLE.encode())
    assert r.status_code == 429 and "Remove a document first" in r.json()["error"]["message"]
    assert [d["filename"] for d in docs(client)] == ["a.txt"]


def test_pdf_page_limit_is_checked_before_extraction(client, settings):
    settings.max_pdf_pages = 2
    r = upload(client, "long.pdf", make_pdf(["one", "two", "three"]))
    assert r.status_code == 413
    assert r.json()["error"]["message"].startswith("This PDF has 3 pages; the limit is 2.")


def test_config_reports_the_limits(client, settings):
    body = client.get("/api/config").json()
    assert body["max_pdf_pages"] == settings.max_pdf_pages
    assert body["max_passages_per_document"] == settings.max_passages_per_document


# ---------- memory across sessions
def add_doc(manager, session, doc_id, texts):
    with manager.pinned(session) as store:
        store.add(make_chunks(doc_id, texts), emb.embed(texts))


def test_idle_sessions_are_unloaded_beyond_the_budget_and_reload_from_disk(tmp_path):
    m = VectorStoreManager(tmp_path, emb.model_name, max_passages=3)
    add_doc(m, "session-aaaaaaaa", "doc1", ["FAISS vectors", "dense search"])
    add_doc(m, "session-bbbbbbbb", "doc2", ["pasta recipe", "boil water"])
    assert m.loaded_sessions == ["session-bbbbbbbb"]  # A was unloaded to stay within 3

    reloaded = m.get("session-aaaaaaaa")
    assert reloaded.passage_count == 2
    assert reloaded.search(emb.embed(["FAISS vectors"])[0], 1)[0].chunk.doc_id == "doc1"
    assert m.loaded_sessions == ["session-aaaaaaaa"]


def test_a_store_being_written_is_never_unloaded(tmp_path):
    m = VectorStoreManager(tmp_path, emb.model_name, max_passages=1)
    with m.pinned("session-aaaaaaaa") as a:
        a.add(make_chunks("doc1", ["one", "two"]), emb.embed(["one", "two"]))
        m.get("session-bbbbbbbb")
        assert "session-aaaaaaaa" in m.loaded_sessions
