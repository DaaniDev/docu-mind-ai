"""Test-only embedders. These are NEVER used by the running application."""

import hashlib
import re

import numpy as np

from app.core.errors import ServiceUnavailable


class HashingEmbedder:
    """Deterministic bag-of-words embedder: texts sharing words get similar vectors."""

    def __init__(self, dim: int = 128, model_name: str = "test/hashing-embedder") -> None:
        self._dim = dim
        self._model_name = model_name
        self.calls = 0  # number of embed() invocations
        self.texts_embedded = 0

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dim

    def embed(self, texts: list[str]) -> np.ndarray:
        self.calls += 1
        self.texts_embedded += len(texts)
        out = np.zeros((len(texts), self._dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"\w+", text.lower()):
                idx = int(hashlib.md5(word.encode()).hexdigest(), 16) % self._dim  # noqa: S324
                out[row, idx] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(norms, 1e-9)


class FailingEmbedder:
    model_name = "test/failing"
    dimension = 8

    def embed(self, texts: list[str]) -> np.ndarray:
        raise ServiceUnavailable("Embedding model unavailable (test).")


class FakeLLM:
    """Scripted LLM for pipeline tests. Test-only: the app never ships a fake provider."""

    name = "fake"
    model = "fake-model"

    def __init__(self, responder) -> None:
        self.responder = responder  # (messages, call_number) -> str
        self.calls: list[list] = []

    def generate(self, messages, *, temperature: float = 0.1, max_tokens: int = 1024):
        from app.generation.base import LLMResult

        self.calls.append(messages)
        return LLMResult(self.responder(messages, len(self.calls)), self.model)

    def stream(self, messages, *, temperature: float = 0.1, max_tokens: int = 1024):
        self.calls.append(messages)
        text = self.responder(messages, len(self.calls))
        yield from re.findall(r"\S+\s*", text)

    def list_models(self) -> list[str]:
        return ["fake-model", "fake-model-2"]
