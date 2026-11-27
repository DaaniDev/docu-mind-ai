from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


MAX_TOP_K = 20
# Ollama names look like "llama3.2:3b" or "namespace/model"; Gemini validates its own names.
MODEL_NAME_PATTERN = r"^[A-Za-z0-9._:/-]+$"


class RetrievalParams(BaseModel):
    top_k: int | None = Field(default=None, ge=1, le=MAX_TOP_K)
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    doc_ids: list[str] | None = Field(default=None, max_length=50)


class SearchRequest(RetrievalParams):
    query: str = Field(min_length=1, max_length=2000)


class ChatRequest(RetrievalParams):
    question: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    provider: Literal["ollama", "gemini"] | None = None
    model: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=MODEL_NAME_PATTERN,
        description="Override the provider's configured model (when the server allows it)",
    )
    debug: bool = False

    @field_validator("model")
    @classmethod
    def _no_path_segments(cls, v: str | None) -> str | None:
        if v is not None and (".." in v or v.startswith("/") or v.endswith("/")):
            raise ValueError("invalid model name")
        return v


class RetrievedChunk(BaseModel):
    rank: int
    score: float
    chunk_id: str
    doc_id: str
    filename: str
    page: int | None
    text: str


class Source(BaseModel):
    index: int = Field(description="The [n] number used in the answer text")
    chunk_id: str
    doc_id: str
    filename: str
    page: int | None
    score: float
    excerpt: str
    cited: bool


class Latency(BaseModel):
    embed_ms: float = 0.0
    search_ms: float = 0.0
    condense_ms: float = 0.0
    generation_ms: float = 0.0
    total_ms: float = 0.0


class SearchResponse(BaseModel):
    query: str
    hits: list[RetrievedChunk]
    latency: Latency


class DebugInfo(BaseModel):
    retrieved: list[RetrievedChunk]
    context_chunks_used: int
    prompt_chars: int
    threshold: float
    top_k: int


class ChatResponse(BaseModel):
    answer: str
    grounded: bool = Field(description="False when the answer could not be found in the documents")
    sources: list[Source]
    standalone_question: str | None = None
    provider: str | None = None
    model: str | None = None
    latency: Latency
    debug: DebugInfo | None = None
