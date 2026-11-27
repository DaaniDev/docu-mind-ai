"""LLM provider abstraction: the RAG pipeline depends only on this interface."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str


class LLMProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str: ...

    def generate(
        self, messages: list[ChatMessage], *, temperature: float = 0.1, max_tokens: int = 1024
    ) -> LLMResult:
        """Return the full completion. Implementations raise ServiceUnavailable on failure."""
        ...

    def stream(
        self, messages: list[ChatMessage], *, temperature: float = 0.1, max_tokens: int = 1024
    ) -> Iterator[str]:
        """Yield text deltas as they are generated."""
        ...

    def list_models(self) -> list[str]:
        """Model names this provider can currently serve."""
        ...
