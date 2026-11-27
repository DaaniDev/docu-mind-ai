"""Gemini provider (Google Generative Language REST API).

The API key is sent in the `x-goog-api-key` header (never in the URL) and is redacted from
every error message and log line.
"""

import json
import logging
import re
from collections.abc import Iterator

import httpx

from app.core.errors import QuotaExceeded, ServiceUnavailable, ValidationFailed
from app.generation.base import ChatMessage, LLMResult

logger = logging.getLogger(__name__)

_MODEL_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 60.0,
        base_url: str = "https://generativelanguage.googleapis.com",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        model = model.removeprefix("models/")
        if not _MODEL_RE.fullmatch(model):
            raise ValidationFailed("Invalid Gemini model name.")
        self._api_key = api_key
        self.model = model
        self._timeout = timeout
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    # ---- helpers
    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self._base_url,
            timeout=self._timeout,
            transport=self._transport,
            headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
        )

    def _redact(self, text: str) -> str:
        return text.replace(self._api_key, "***") if self._api_key else text

    def _body(self, messages: list[ChatMessage], temperature: float, max_tokens: int) -> dict:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        body: dict = {
            "contents": [
                {
                    "role": "model" if m.role == "assistant" else "user",
                    "parts": [{"text": m.content}],
                }
                for m in messages
                if m.role != "system"
            ],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    def _error_message(self, response: httpx.Response) -> str:
        try:
            return self._redact(str(response.json().get("error", {}).get("message", "")))[:200]
        except Exception:
            return ""

    def _check(self, response: httpx.Response) -> None:
        code = response.status_code
        if code < 400:
            return
        detail = self._error_message(response)
        if code == 429:
            raise QuotaExceeded("Gemini rate limit or free-tier quota exceeded. Try again later.")
        if code == 401 and "ACCESS_TOKEN_TYPE_UNSUPPORTED" in response.text:
            raise ServiceUnavailable(
                f"Gemini doesn't accept this key type for '{self.model}'. "
                "Newer keys (starting AQ.) need a current model such as gemini-3.5-flash-lite."
            )
        if code in (401, 403) or (code == 400 and "api key" in detail.lower()):
            raise ServiceUnavailable("Gemini rejected the API key or denied access.")
        if code == 404:
            raise ServiceUnavailable(
                f"Gemini model '{self.model}' was not found or is not available to this key."
            )
        if code >= 500:
            raise ServiceUnavailable("Gemini is temporarily unavailable. Try again shortly.")
        raise ServiceUnavailable(f"Gemini rejected the request (HTTP {code}): {detail}")

    def _wrap(self, exc: httpx.HTTPError) -> ServiceUnavailable:
        if isinstance(exc, httpx.TimeoutException):
            return ServiceUnavailable("Gemini timed out while generating a response.")
        return ServiceUnavailable(f"Could not reach Gemini ({type(exc).__name__}).")

    def _extract_text(self, data: dict) -> str:
        if block := (data.get("promptFeedback") or {}).get("blockReason"):
            raise ServiceUnavailable(f"Gemini blocked the prompt ({block}).")
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts)
        if not text and candidates[0].get("finishReason") == "MAX_TOKENS":
            raise ServiceUnavailable(
                "Gemini used the whole token budget before writing an answer "
                "(thinking models spend tokens on reasoning). Try a non-thinking model."
            )
        return text

    # ---- public API
    def generate(
        self, messages: list[ChatMessage], *, temperature: float = 0.1, max_tokens: int = 1024
    ) -> LLMResult:
        path = f"/v1beta/models/{self.model}:generateContent"
        try:
            with self._client() as client:
                response = client.post(path, json=self._body(messages, temperature, max_tokens))
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc
        self._check(response)
        return LLMResult(text=self._extract_text(response.json()), model=self.model)

    def stream(
        self, messages: list[ChatMessage], *, temperature: float = 0.1, max_tokens: int = 1024
    ) -> Iterator[str]:
        path = f"/v1beta/models/{self.model}:streamGenerateContent"
        body = self._body(messages, temperature, max_tokens)
        try:
            with (
                self._client() as client,
                client.stream("POST", path, params={"alt": "sse"}, json=body) as r,
            ):
                if r.status_code >= 400:
                    r.read()
                    self._check(r)
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if not payload:
                        continue
                    obj = json.loads(payload)
                    if "error" in obj:
                        msg = self._redact(str(obj["error"].get("message", "")))[:200]
                        raise ServiceUnavailable(f"Gemini error: {msg}")
                    if text := self._extract_text(obj):
                        yield text
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc

    def list_models(self) -> list[str]:
        names: list[str] = []
        token: str | None = None
        try:
            with self._client() as client:
                for _ in range(5):  # cap pagination
                    params = {"pageSize": 100, **({"pageToken": token} if token else {})}
                    response = client.get("/v1beta/models", params=params)
                    self._check(response)
                    data = response.json()
                    for m in data.get("models", []):
                        if "generateContent" in m.get("supportedGenerationMethods", []):
                            names.append(m["name"].removeprefix("models/"))
                    token = data.get("nextPageToken")
                    if not token:
                        break
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc
        return sorted(names)
