import json

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import QuotaExceeded, ServiceUnavailable, ValidationFailed
from app.generation.base import ChatMessage
from app.generation.gemini import GeminiProvider
from app.generation.ollama import OllamaProvider
from app.generation.registry import create_provider

MESSAGES = [
    ChatMessage("system", "Be brief."),
    ChatMessage("user", "Hi"),
    ChatMessage("assistant", "Hello"),
    ChatMessage("user", "What is FAISS?"),
]
KEY = "AIzaSy-super-secret-key"


def mock(handler) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def ollama(handler) -> OllamaProvider:
    return OllamaProvider("http://ollama.test:11434/", "llama3.2", 5, mock(handler))


def gemini(handler, model="gemini-test") -> GeminiProvider:
    return GeminiProvider(KEY, model, 5, "https://gemini.test", mock(handler))


# ======================= Ollama
def test_ollama_generate_request_and_response():
    seen = {}

    def handler(request):
        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "Hi!"}})

    result = ollama(handler).generate(MESSAGES, temperature=0.3, max_tokens=50)
    assert result.text == "Hi!" and result.model == "llama3.2"
    assert seen["url"] == "http://ollama.test:11434/api/chat"
    body = seen["body"]
    assert body["model"] == "llama3.2" and body["stream"] is False
    assert body["options"] == {"temperature": 0.3, "num_predict": 50}
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "user"]


def test_ollama_stream_yields_deltas_and_stops_at_done():
    lines = [
        {"message": {"content": "FAISS "}, "done": False},
        {"message": {"content": "is a library."}, "done": False},
        {"message": {"content": ""}, "done": True},
        {"message": {"content": "IGNORED"}, "done": False},
    ]
    seen = {}

    def handler(request):
        seen["stream"] = json.loads(request.content)["stream"]
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines) + "\n")

    assert list(ollama(handler).stream(MESSAGES)) == ["FAISS ", "is a library."]
    assert seen["stream"] is True


def test_ollama_connection_error_message():
    def handler(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(ServiceUnavailable, match="Is it running"):
        ollama(handler).generate(MESSAGES)
    with pytest.raises(ServiceUnavailable, match="Is it running"):
        list(ollama(handler).stream(MESSAGES))


def test_ollama_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(ServiceUnavailable, match="timed out"):
        ollama(handler).generate(MESSAGES)


def test_ollama_model_not_pulled_suggests_command():
    def handler(request):
        return httpx.Response(404, json={"error": "model 'llama3.2' not found"})

    with pytest.raises(ServiceUnavailable, match="ollama pull llama3.2"):
        ollama(handler).generate(MESSAGES)
    with pytest.raises(ServiceUnavailable, match="ollama pull llama3.2"):
        list(ollama(handler).stream(MESSAGES))


def test_ollama_server_error_and_midstream_error():
    with pytest.raises(ServiceUnavailable, match="HTTP 500"):
        ollama(lambda r: httpx.Response(500, json={"error": "boom"})).generate(MESSAGES)

    body = json.dumps({"message": {"content": "partial"}}) + "\n" + json.dumps({"error": "oom"})
    with pytest.raises(ServiceUnavailable, match="oom"):
        list(ollama(lambda r: httpx.Response(200, content=body)).stream(MESSAGES))


def test_ollama_list_models():
    def handler(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": "b:latest"}, {"name": "a:7b"}]})

    assert ollama(handler).list_models() == ["a:7b", "b:latest"]


# ======================= Gemini
def test_gemini_generate_request_shape_and_key_in_header_only():
    seen = {}

    def handler(request):
        seen["url"] = request.url
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "A "}, {"text": "library [1]."}]}}]
            },
        )

    result = gemini(handler).generate(MESSAGES, temperature=0.2, max_tokens=64)
    assert result.text == "A library [1]." and result.model == "gemini-test"
    assert seen["url"].path == "/v1beta/models/gemini-test:generateContent"
    assert seen["headers"]["x-goog-api-key"] == KEY
    assert KEY not in str(seen["url"])  # never in the URL / query string
    body = seen["body"]
    assert body["systemInstruction"] == {"parts": [{"text": "Be brief."}]}
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["contents"][2]["parts"] == [{"text": "What is FAISS?"}]
    assert body["generationConfig"] == {"temperature": 0.2, "maxOutputTokens": 64}


def test_gemini_no_system_message_omits_system_instruction():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "x"}]}}]})

    gemini(handler).generate([ChatMessage("user", "hi")])
    assert "systemInstruction" not in seen["body"]


def test_gemini_blocked_prompt_and_empty_candidates():
    blocked = httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})
    with pytest.raises(ServiceUnavailable, match="SAFETY"):
        gemini(lambda r: blocked).generate(MESSAGES)
    assert gemini(lambda r: httpx.Response(200, json={})).generate(MESSAGES).text == ""


def test_gemini_max_tokens_without_text_is_explained():
    data = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}]}
    with pytest.raises(ServiceUnavailable, match="token budget"):
        gemini(lambda r: httpx.Response(200, json=data)).generate(MESSAGES)


@pytest.mark.parametrize(
    ("status", "exc", "match"),
    [
        (429, QuotaExceeded, "quota"),
        (403, ServiceUnavailable, "API key"),
        (401, ServiceUnavailable, "API key"),
        (404, ServiceUnavailable, "not found"),
        (503, ServiceUnavailable, "temporarily unavailable"),
    ],
)
def test_gemini_http_errors_are_mapped(status, exc, match):
    provider = gemini(lambda r: httpx.Response(status, json={"error": {"message": "nope"}}))
    with pytest.raises(exc, match=match):
        provider.generate(MESSAGES)
    with pytest.raises(exc, match=match):
        list(provider.stream(MESSAGES))


def test_gemini_invalid_key_400_is_recognised():
    resp = httpx.Response(
        400, json={"error": {"message": "API key not valid. Please pass a valid API key."}}
    )
    with pytest.raises(ServiceUnavailable, match="rejected the API key"):
        gemini(lambda r: resp).generate(MESSAGES)


def test_gemini_auth_key_with_unsupported_model_is_explained():
    resp = httpx.Response(
        401,
        json={
            "error": {
                "code": 401,
                "message": "Request had invalid authentication credentials.",
                "status": "UNAUTHENTICATED",
                "details": [{"reason": "ACCESS_TOKEN_TYPE_UNSUPPORTED"}],
            }
        },
    )
    with pytest.raises(ServiceUnavailable, match="current model"):
        gemini(lambda r: resp, model="gemini-old").generate(MESSAGES)


def test_gemini_error_text_never_contains_the_key():
    resp = httpx.Response(400, json={"error": {"message": f"bad request for key {KEY} here"}})
    with pytest.raises(ServiceUnavailable) as info:
        gemini(lambda r: resp).generate(MESSAGES)
    assert KEY not in str(info.value)
    assert "***" in str(info.value)


def test_gemini_stream_sse():
    events = [
        {"candidates": [{"content": {"parts": [{"text": "FAISS "}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "is fast [1]."}]}}]},
        {"candidates": [{"finishReason": "STOP", "content": {"parts": []}}]},
    ]
    sse = ": keepalive\n\n" + "".join(f"data: {json.dumps(e)}\n\n" for e in events)
    seen = {}

    def handler(request):
        seen["url"] = request.url
        return httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})

    assert list(gemini(handler).stream(MESSAGES)) == ["FAISS ", "is fast [1]."]
    assert seen["url"].path == "/v1beta/models/gemini-test:streamGenerateContent"
    assert seen["url"].params["alt"] == "sse"
    assert KEY not in str(seen["url"])


def test_gemini_stream_error_event():
    sse = f"data: {json.dumps({'error': {'message': 'overloaded'}})}\n\n"
    with pytest.raises(ServiceUnavailable, match="overloaded"):
        list(gemini(lambda r: httpx.Response(200, content=sse)).stream(MESSAGES))


def test_gemini_model_name_validation_and_prefix():
    for bad in ["../evil", "a/b", "x y", ""]:
        with pytest.raises(ValidationFailed):
            GeminiProvider(KEY, bad)
    assert GeminiProvider(KEY, "models/gemini-x").model == "gemini-x"


def test_gemini_list_models_filters_and_paginates():
    pages = {
        None: {
            "models": [
                {"name": "models/gemini-b", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/embed-1", "supportedGenerationMethods": ["embedContent"]},
            ],
            "nextPageToken": "p2",
        },
        "p2": {
            "models": [
                {"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent"]}
            ]
        },
    }

    def handler(request):
        return httpx.Response(200, json=pages[request.url.params.get("pageToken")])

    assert gemini(handler).list_models() == ["gemini-a", "gemini-b"]


# ======================= registry / config
def settings(**kw) -> Settings:
    return Settings(_env_file=None, gemini_api_key=kw.pop("gemini_api_key", None), **kw)


def test_registry_local_default_is_ollama_without_network():
    provider = create_provider(settings())
    assert isinstance(provider, OllamaProvider) and provider.model == "llama3.2"


def test_registry_gemini_requires_key():
    with pytest.raises(ServiceUnavailable, match="DOCUMIND_GEMINI_API_KEY"):
        create_provider(settings(), "gemini")
    with pytest.raises(ServiceUnavailable):
        create_provider(settings(gemini_api_key=""), "gemini")
    provider = create_provider(settings(gemini_api_key=KEY), "gemini")
    assert isinstance(provider, GeminiProvider)


def test_cloud_mode_never_uses_ollama():
    cloud = settings(environment="cloud", gemini_api_key=KEY)
    assert cloud.effective_default_provider == "gemini"
    assert isinstance(create_provider(cloud), GeminiProvider)
    with pytest.raises(ServiceUnavailable, match="cloud mode"):
        create_provider(cloud, "ollama")


def test_unknown_provider_rejected():
    with pytest.raises(ServiceUnavailable):
        create_provider(settings(), "openai")


def test_api_key_is_not_printed_by_settings_repr():
    assert KEY not in repr(settings(gemini_api_key=KEY))


def test_registry_model_override_is_used_when_allowed():
    s = Settings(environment="local", gemini_api_key="k", _env_file=None)
    assert create_provider(s, "ollama", "llama3.2:3b").model == "llama3.2:3b"
    assert create_provider(s, "gemini", "gemini-2.5-flash").model == "gemini-2.5-flash"
    assert create_provider(s, "ollama").model == s.ollama_model


def test_registry_model_override_rejected_when_disabled():
    s = Settings(environment="cloud", gemini_api_key="k", _env_file=None)
    with pytest.raises(ValidationFailed, match="disabled"):
        create_provider(s, "gemini", "gemini-2.5-pro")
    assert create_provider(s, "gemini").model == s.gemini_model
