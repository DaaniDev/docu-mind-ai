from app.core.config import Settings, get_settings
from app.main import app
from tests.conftest import SESSION_A, SESSION_B, make_pdf, upload

SAMPLE = "Retrieval augmented generation combines search with language models. " * 20


def test_upload_txt_and_md(client):
    r = upload(client, "notes.txt", SAMPLE.encode())
    assert r.status_code == 201
    body = r.json()
    assert body["file_type"] == "txt" and body["page_count"] == 1
    assert body["char_count"] > 100

    r = upload(client, "readme.md", b"# Title\n\nSome **markdown** body text.")
    assert r.status_code == 201 and r.json()["file_type"] == "md"


def test_upload_pdf_preserves_pages(client):
    pdf = make_pdf(["Alpha page text.", "Beta page text.", "Gamma page text."])
    r = upload(client, "paper.pdf", pdf)
    assert r.status_code == 201
    doc = r.json()
    assert doc["page_count"] == 3

    prev = client.get(
        f"/api/documents/{doc['id']}/chunks", params={"strategy": "fixed"}, headers=SESSION_A
    ).json()
    assert [c["page"] for c in prev["chunks"]] == [1, 2, 3]
    assert "Beta" in prev["chunks"][1]["text"]


def test_list_and_delete(client):
    doc = upload(client, "a.txt", SAMPLE.encode()).json()
    listing = client.get("/api/documents", headers=SESSION_A).json()
    assert [d["id"] for d in listing["documents"]] == [doc["id"]]
    assert listing["max_files"] == 3

    assert client.delete(f"/api/documents/{doc['id']}", headers=SESSION_A).status_code == 204
    assert client.get("/api/documents", headers=SESSION_A).json()["documents"] == []
    assert client.delete(f"/api/documents/{doc['id']}", headers=SESSION_A).status_code == 404


def test_sessions_are_isolated(client):
    doc = upload(client, "a.txt", SAMPLE.encode(), SESSION_A).json()
    assert client.get("/api/documents", headers=SESSION_B).json()["documents"] == []
    assert client.delete(f"/api/documents/{doc['id']}", headers=SESSION_B).status_code == 404
    assert client.get(f"/api/documents/{doc['id']}/chunks", headers=SESSION_B).status_code == 404
    assert len(client.get("/api/documents", headers=SESSION_A).json()["documents"]) == 1


def test_requires_session_header(client):
    r = client.get("/api/documents")
    assert r.status_code == 422


def test_unsupported_extension(client):
    r = upload(client, "evil.exe", b"MZ")
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_file_type"


def test_fake_pdf_rejected(client):
    r = upload(client, "fake.pdf", b"this is not a pdf")
    assert r.status_code == 422


def test_corrupt_pdf_rejected(client):
    r = upload(client, "bad.pdf", b"%PDF-1.4\n garbage garbage")
    assert r.status_code == 422


def test_binary_txt_rejected(client):
    assert upload(client, "bin.txt", b"abc\x00\x01\x02def").status_code == 422


def test_empty_file_rejected(client):
    assert upload(client, "empty.txt", b"").status_code == 422


def test_blank_pdf_without_text_rejected(client):
    r = upload(client, "blank.pdf", make_pdf([""]))
    assert r.status_code == 422
    assert "extractable text" in r.json()["error"]["message"]


def test_too_large(client):
    r = upload(client, "big.txt", b"a" * (1024 * 1024 + 1))
    assert r.status_code == 413


def test_file_quota(client):
    for i in range(3):
        assert upload(client, f"d{i}.txt", SAMPLE.encode()).status_code == 201
    r = upload(client, "d4.txt", SAMPLE.encode())
    assert r.status_code == 429
    # another session is unaffected
    assert upload(client, "d.txt", SAMPLE.encode(), SESSION_B).status_code == 201


def test_filename_is_sanitized_and_not_used_as_path(client, settings):
    r = upload(client, "../../etc/passwd.txt", SAMPLE.encode())
    assert r.status_code == 201
    assert r.json()["filename"] == "passwd.txt"
    assert not (settings.data_dir.parent / "etc").exists()


def test_doc_id_traversal_rejected(client):
    assert client.get("/api/documents/..%2F..%2Fx/chunks", headers=SESSION_A).status_code == 404


def test_chunk_preview_strategies_and_validation(client):
    doc = upload(client, "a.txt", SAMPLE.encode()).json()
    url = f"/api/documents/{doc['id']}/chunks"
    counts = {}
    for strategy in ("fixed", "overlap", "sentence"):
        r = client.get(
            url, params={"strategy": strategy, "chunk_size": 300, "overlap": 50}, headers=SESSION_A
        )
        assert r.status_code == 200
        counts[strategy] = r.json()["total_chunks"]
    assert all(c > 1 for c in counts.values())

    bad = client.get(url, params={"chunk_size": 200, "overlap": 200}, headers=SESSION_A)
    assert bad.status_code == 422
    assert client.get(url, params={"strategy": "nope"}, headers=SESSION_A).status_code == 422


def test_cp1252_text_decodes(client):
    data = "Café résumé naïve ".encode("cp1252") * 20
    assert upload(client, "legacy.txt", data).status_code == 201


def test_settings_override_is_isolated_from_real_data(client, settings):
    app.dependency_overrides[get_settings] = lambda: Settings(
        data_dir=settings.data_dir, background_indexing=False, _env_file=None
    )
    assert upload(client, "a.txt", SAMPLE.encode()).status_code == 201
    assert (settings.data_dir / "uploads" / "session-aaaaaaaa").exists()


def test_upload_is_copied_to_disk_in_pieces_and_oversize_leaves_nothing(tmp_path):
    import io

    import pytest

    from app.core.errors import PayloadTooLarge
    from app.ingestion.store import DocumentStore

    store = DocumentStore(tmp_path)
    doc = "a" * 32
    path, size = store.save_original("session-aaaaaaaa", doc, "txt", io.BytesIO(b"x" * 3000), 4000)
    assert size == 3000 and path.read_bytes() == b"x" * 3000

    big = "b" * 32
    with pytest.raises(PayloadTooLarge):
        store.save_original("session-aaaaaaaa", big, "txt", io.BytesIO(b"y" * 5000), 4000)
    assert not (tmp_path / "session-aaaaaaaa" / big).exists()


def test_pdf_parsed_from_file_matches_parsing_from_memory(tmp_path):
    from app.ingestion.parsers import parse_document

    data = make_pdf(["First page about FAISS.", "Second page about BM25.", "Third page."])
    saved = tmp_path / "doc.pdf"
    saved.write_bytes(data)
    assert parse_document(".pdf", saved) == parse_document(".pdf", data)
    assert [p.page_number for p in parse_document(".pdf", saved)] == [1, 2, 3]
