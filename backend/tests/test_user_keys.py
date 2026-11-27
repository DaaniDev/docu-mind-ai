"""Bring-your-own-key: a user's Gemini key sent per request in the X-Gemini-Key header."""

import pytest

from app.api.deps import get_llm_factory
from app.core.config import Settings
from app.core.errors import ServiceUnavailable, ValidationFailed
from app.generation.gemini import GeminiProvider
from app.generation.registry import create_provider
from app.main import app
from tests.conftest import SESSION_A
from tests.test_rag import index_corpus

USER_KEY = "AIzaSyUserOwnKey_0123456789abcdefghij"
SERVER_KEY = "AIzaSyServerKey_9876543210zyxwvutsrqp"


def with_key(key: str = USER_KEY) -> dict:
    return {**SESSION_A, "X-Gemini-Key": key}


def recording_factory(llm, seen: list):
    def factory(name=None, model=None, api_key=None):
        seen.append({"name": name, "model": model, "api_key": api_key})
        return llm

    return factory


# ---------- API: header handling
def test_user_key_reaches_the_provider_factory_for_chat_and_stream(client, llm):
    index_corpus(client)
    seen: list = []
    app.dependency_overrides[get_llm_factory] = lambda: recording_factory(llm, seen)
    body = {"question": "FAISS dense vectors", "threshold": 0.1, "provider": "gemini"}

    assert client.post("/api/chat", json=body, headers=with_key()).status_code == 200
    with client.stream("POST", "/api/chat/stream", json=body, headers=with_key()) as r:
        assert r.status_code == 200
        r.read()
    assert [s["api_key"] for s in seen] == [USER_KEY, USER_KEY]


def test_new_auth_keys_starting_aq_are_accepted(client, llm):
    index_corpus(client)
    seen: list = []
    aq_key = "AQ.Ab8RN6JywhTw4HqaKz_example-auth-key-0123456789abcd"
    app.dependency_overrides[get_llm_factory] = lambda: recording_factory(llm, seen)
    r = client.post("/api/chat", json={"question": "q", "threshold": 0.1}, headers=with_key(aq_key))
    assert r.status_code == 200 and seen[0]["api_key"] == aq_key


def test_no_header_means_no_user_key(client, llm):
    index_corpus(client)
    seen: list = []
    app.dependency_overrides[get_llm_factory] = lambda: recording_factory(llm, seen)
    client.post("/api/chat", json={"question": "q", "threshold": 0.1}, headers=SESSION_A)
    client.post("/api/chat", json={"question": "q"}, headers={**SESSION_A, "X-Gemini-Key": " "})
    assert [s["api_key"] for s in seen] == [None, None]


@pytest.mark.parametrize("bad", ["short", "has spaces in the key value here", "AIza" + "x" * 300])
def test_malformed_key_is_rejected_without_echoing_it(chat_client, bad):
    r = chat_client.post("/api/chat", json={"question": "q"}, headers=with_key(bad))
    assert r.status_code == 422
    assert "doesn't look like a Gemini API key" in r.json()["error"]["message"]
    assert bad not in r.text


def test_user_keys_can_be_disabled(chat_client, settings):
    settings.allow_user_api_keys = False
    r = chat_client.post("/api/chat", json={"question": "q"}, headers=with_key())
    assert r.status_code == 422
    assert "doesn't accept" in r.json()["error"]["message"]
    assert USER_KEY not in r.text


def test_gemini_without_any_key_explains_how_to_add_one(client):
    r = client.post("/api/chat", json={"question": "q", "provider": "gemini"}, headers=SESSION_A)
    assert r.status_code == 503
    assert "Add your own key in Settings" in r.json()["error"]["message"]


def test_model_list_uses_the_user_key(client, llm):
    seen: list = []
    llm.list_models = lambda: ["gemini-a", "gemini-b"]
    app.dependency_overrides[get_llm_factory] = lambda: recording_factory(llm, seen)
    r = client.get("/api/providers/gemini/models", headers=with_key())
    assert r.status_code == 200 and r.json()["models"] == ["gemini-a", "gemini-b"]
    assert seen[0] == {"name": "gemini", "model": None, "api_key": USER_KEY}


def test_config_reports_user_keys_and_ignores_an_empty_server_key(client, settings):
    settings.gemini_api_key = ""  # an empty DOCUMIND_GEMINI_API_KEY= line in .env
    body = client.get("/api/config").json()
    assert body["user_api_keys"] is True
    assert {p["name"]: p["configured"] for p in body["providers"]}["gemini"] is False


# ---------- registry
def server(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_user_key_takes_precedence_over_the_server_key():
    provider = create_provider(server(gemini_api_key=SERVER_KEY), "gemini", api_key=USER_KEY)
    assert isinstance(provider, GeminiProvider)
    assert provider._api_key == USER_KEY
    assert create_provider(server(gemini_api_key=SERVER_KEY), "gemini")._api_key == SERVER_KEY


def test_server_key_is_optional_when_the_user_brings_one():
    assert create_provider(server(), "gemini", api_key=USER_KEY)._api_key == USER_KEY
    with pytest.raises(ServiceUnavailable, match="needs an API key"):
        create_provider(server(gemini_api_key="  "), "gemini")


def test_model_choice_is_allowed_with_own_key_even_in_cloud_mode():
    cloud = server(environment="cloud", gemini_api_key=SERVER_KEY)
    with pytest.raises(ValidationFailed, match="disabled"):
        create_provider(cloud, "gemini", "gemini-3.6-flash")
    own = create_provider(cloud, "gemini", "gemini-3.6-flash", api_key=USER_KEY)
    assert own.model == "gemini-3.6-flash" and own._api_key == USER_KEY


def test_default_upload_limit_is_50_mb():
    assert server().max_upload_mb == 50
