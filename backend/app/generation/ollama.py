"""Ollama provider (local LLM via the Ollama HTTP API)."""

import json
import logging
from collections.abc import Iterator

import httpx

from app.core.errors import ServiceUnavailable
from app.generation.base import ChatMessage, LLMResult

logger = logging.getLogger(__name__)


def _error_text(response: httpx.Response) -> str:
    try:
        return str(response.json().get("error", ""))[:200]
    except Exception:
        return response.text[:200]


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._timeout = timeout
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url, timeout=self._timeout, transport=self._transport
        )

    def _payload(
        self, messages: list[ChatMessage], temperature: float, max_tokens: int, stream: bool
    ) -> dict:
        return {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": stream,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }

    def _check(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        detail = _error_text(response)
        if response.status_code == 404:
            raise ServiceUnavailable(
                f"Ollama model '{self.model}' was not found. Run: ollama pull {self.model}"
            )
        raise ServiceUnavailable(f"Ollama returned HTTP {response.status_code}: {detail}")

    def _wrap(self, exc: httpx.HTTPError) -> ServiceUnavailable:
        if isinstance(exc, httpx.ConnectError):
            return ServiceUnavailable(f"Cannot reach Ollama at {self.base_url}. Is it running?")
        if isinstance(exc, httpx.TimeoutException):
            return ServiceUnavailable("Ollama timed out while generating a response.")
        return ServiceUnavailable(f"Ollama request failed: {type(exc).__name__}")

    def generate(
        self, messages: list[ChatMessage], *, temperature: float = 0.1, max_tokens: int = 1024
    ) -> LLMResult:
        try:
            with self._client() as client:
                response = client.post(
                    "/api/chat", json=self._payload(messages, temperature, max_tokens, False)
                )
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc
        self._check(response)
        text = (response.json().get("message") or {}).get("content", "")
        return LLMResult(text=text, model=self.model)

    def stream(
        self, messages: list[ChatMessage], *, temperature: float = 0.1, max_tokens: int = 1024
    ) -> Iterator[str]:
        payload = self._payload(messages, temperature, max_tokens, True)
        try:
            with self._client() as client, client.stream("POST", "/api/chat", json=payload) as r:
                if r.status_code >= 400:
                    r.read()
                    self._check(r)
                for line in r.iter_lines():
                    if not line.strip():
                        continue
                    obj = json.loads(line)
                    if "error" in obj:
                        raise ServiceUnavailable(f"Ollama error: {str(obj['error'])[:200]}")
                    if content := (obj.get("message") or {}).get("content"):
                        yield content
                    if obj.get("done"):
                        break
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc

    def list_models(self) -> list[str]:
        try:
            with self._client() as client:
                response = client.get("/api/tags")
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc
        self._check(response)
        return sorted(m["name"] for m in response.json().get("models", []))
