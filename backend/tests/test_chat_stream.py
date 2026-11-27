import json

from app.api.deps import get_llm_factory
from app.generation.prompts import NO_DOCUMENTS_ANSWER, NOT_FOUND_ANSWER
from app.main import app
from tests.conftest import SESSION_A, SESSION_B
from tests.fakes import FakeLLM
from tests.test_rag import index_corpus


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def stream(client, question="similarity search dense vectors", headers=SESSION_A, **extra):
    body = {"question": question, "threshold": 0.1, **extra}
    return client.post("/api/chat/stream", json=body, headers=headers)


def test_stream_event_order_and_final_answer(chat_client, llm):
    index_corpus(chat_client)
    llm.responder = lambda m, n: "FAISS does fast similarity search [1]."
    r = stream(chat_client)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache"

    events = parse_sse(r.text)
    names = [name for name, _ in events]
    assert names[0] == "retrieved" and names[-1] == "done"
    assert set(names[1:-1]) == {"token"} and len(names) > 3

    retrieved = events[0][1]["sources"]
    assert retrieved and all(s["cited"] is False for s in retrieved)  # candidates, not yet cited
    tokens = "".join(d["text"] for n, d in events if n == "token")
    done = events[-1][1]
    assert tokens.strip() == done["answer"] == "FAISS does fast similarity search [1]."
    assert done["grounded"] is True and done["sources"][0]["cited"] is True
    assert done["provider"] == "fake" and done["latency"]["generation_ms"] >= 0


def test_stream_guard_makes_no_llm_call(chat_client, llm):
    index_corpus(chat_client)
    r = stream(chat_client, "quantum chromodynamics gluon confinement", threshold=0.5)
    events = parse_sse(r.text)
    assert [n for n, _ in events] == ["done"]
    assert events[0][1]["answer"] == NOT_FOUND_ANSWER and events[0][1]["grounded"] is False
    assert llm.calls == []


def test_stream_empty_index(chat_client, llm):
    events = parse_sse(stream(chat_client, headers=SESSION_B).text)
    assert [n for n, _ in events] == ["done"]
    assert events[0][1]["answer"] == NO_DOCUMENTS_ANSWER and llm.calls == []


def test_stream_not_found_reply_is_normalised_in_done(chat_client, llm):
    index_corpus(chat_client)
    llm.responder = lambda m, n: NOT_FOUND_ANSWER + " The excerpts do not say."
    events = parse_sse(stream(chat_client).text)
    done = events[-1][1]
    assert done["answer"] == NOT_FOUND_ANSWER and done["grounded"] is False
    assert done["sources"] == []


def test_stream_follow_up_uses_rewrite(chat_client, llm):
    index_corpus(chat_client)
    llm.responder = lambda m, n: (
        "similarity search dense vectors FAISS" if n == 1 else "It searches vectors [1]."
    )
    history = [
        {"role": "user", "content": "Tell me about FAISS."},
        {"role": "assistant", "content": "A library."},
    ]
    events = parse_sse(stream(chat_client, "What does it do?", history=history).text)
    assert events[0][1]["standalone_question"] == "similarity search dense vectors FAISS"
    assert events[-1][1]["answer"] == "It searches vectors [1]."


def test_stream_midstream_failure_becomes_error_event(chat_client):
    index_corpus(chat_client)

    def exploding(messages, n):
        raise RuntimeError("model crashed")

    app.dependency_overrides[get_llm_factory] = lambda: (
        lambda name=None, model=None, api_key=None: FakeLLM(exploding)
    )
    events = parse_sse(stream(chat_client).text)
    names = [n for n, _ in events]
    assert names[0] == "retrieved" and names[-1] == "error"
    assert "done" not in names
    assert events[-1][1]["code"] == "internal_error"
    assert "model crashed" not in json.dumps(events[-1][1])  # internals are not leaked


def test_stream_provider_not_configured_is_http_503(client):
    index_corpus(client)
    r = stream(client, provider="gemini")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "service_unavailable"


def test_stream_requires_session(chat_client):
    r = chat_client.post("/api/chat/stream", json={"question": "hi"})
    assert r.status_code == 422


def test_provider_models_endpoint(chat_client):
    r = chat_client.get("/api/providers/gemini/models", headers=SESSION_A)
    assert r.status_code == 200
    assert r.json() == {
        "provider": "gemini",
        "default_model": "fake-model",
        "models": ["fake-model", "fake-model-2"],
    }
    assert chat_client.get("/api/providers/openai/models", headers=SESSION_A).status_code == 404


def test_provider_models_unconfigured_is_503(client):
    assert client.get("/api/providers/gemini/models", headers=SESSION_A).status_code == 503


def test_config_lists_models_and_hides_key(client):
    body = client.get("/api/config").json()
    assert {p["name"]: p["model"] for p in body["providers"]} == {
        "ollama": "llama3.2",
        "gemini": "gemini-3.5-flash-lite",
    }
    assert not any(k in client.get("/api/config").text for k in ("AIza", 'api_key"'))
