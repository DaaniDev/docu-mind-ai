import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
from app.core.errors import register_error_handlers
from app.core.session import get_session_id


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["app"] == "DocuMind AI"


def test_config_never_leaks_secrets(client, settings):
    settings.gemini_api_key = SecretStr("AIzaSy-server-secret-value-1234567")
    r = client.get("/api/config")
    assert r.status_code == 200
    assert "server-secret-value" not in r.text and "secret" not in r.text.lower()
    assert {p["name"] for p in r.json()["providers"]} == {"ollama", "gemini"}


def test_settings_defaults_and_parsing():
    s = Settings(cors_origins="http://a.com, http://b.com", log_level="debug", _env_file=None)
    assert s.cors_origin_list == ["http://a.com", "http://b.com"]
    assert s.log_level == "DEBUG"
    assert s.max_upload_bytes == s.max_upload_mb * 1024 * 1024


@pytest.fixture
def session_client():
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/whoami")
    def whoami(sid: str = Depends(get_session_id)):
        return {"sid": sid}

    return TestClient(app)


def test_session_header_required(session_client):
    r = session_client.get("/whoami")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_failed"


def test_session_header_rejects_path_traversal(session_client):
    r = session_client.get("/whoami", headers={"X-Session-ID": "../../etc/passwd"})
    assert r.status_code == 422


def test_session_header_ok(session_client):
    r = session_client.get("/whoami", headers={"X-Session-ID": "abcdef123456"})
    assert r.status_code == 200
    assert r.json() == {"sid": "abcdef123456"}


def test_config_exposes_retrieval_and_chunking_defaults(client, settings):
    body = client.get("/api/config").json()
    assert body["retrieval"] == {
        "top_k": settings.default_top_k,
        "max_top_k": 20,
        "threshold": settings.default_threshold,
        "modes": ["semantic"],
        "reranking": False,
    }
    chunking = body["chunking"]
    assert chunking["strategy"] == settings.default_chunk_strategy
    assert set(chunking["strategies"]) == {"fixed", "overlap", "sentence"}
    assert chunking["min_chunk_size"] <= chunking["chunk_size"] <= chunking["max_chunk_size"]


@pytest.mark.parametrize(
    ("environment", "override", "expected"),
    [("local", None, True), ("cloud", None, False), ("cloud", True, True), ("local", False, False)],
)
def test_model_selection_defaults_by_environment(environment, override, expected):
    s = Settings(environment=environment, allow_model_selection=override, _env_file=None)
    assert s.model_selection_enabled is expected


def test_root_and_health_alias_answer_without_a_session(client):
    assert client.get("/health").json() == {"status": "ok"}
    root = client.get("/").json()
    assert root["status"] == "ok" and root["docs"] == "/docs"


@pytest.mark.parametrize(
    ("environment", "override", "expected"),
    [("cloud", None, 1), ("local", None, 0), ("cloud", 3, 3), ("local", 1, 1)],
)
def test_embedding_threads_follow_the_environment(environment, override, expected):
    s = Settings(environment=environment, embedding_threads=override, _env_file=None)
    assert s.effective_embedding_threads == expected
