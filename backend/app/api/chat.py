import json
import logging
from collections.abc import Iterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.api.deps import (
    LLMFactoryDep,
    RetrieverDep,
    SessionDep,
    SettingsDep,
    UserGeminiKeyDep,
)
from app.core.errors import AppError, NotFound
from app.pipeline.rag import RagPipeline, to_retrieved
from app.schemas.chat import ChatRequest, ChatResponse, Latency, SearchRequest, SearchResponse
from app.schemas.common import ProviderModels

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


@router.post("/search", response_model=SearchResponse)
def search(
    body: SearchRequest, session_id: SessionDep, retriever: RetrieverDep, settings: SettingsDep
) -> SearchResponse:
    """Retrieval only (no LLM): ranked chunks with similarity scores and timings."""
    result = retriever.retrieve(
        session_id,
        body.query,
        body.top_k or settings.default_top_k,
        settings.default_threshold if body.threshold is None else body.threshold,
        set(body.doc_ids) if body.doc_ids else None,
    )
    return SearchResponse(
        query=body.query,
        hits=to_retrieved(result.hits),
        latency=Latency(
            embed_ms=result.embed_ms,
            search_ms=result.search_ms,
            total_ms=result.embed_ms + result.search_ms,
        ),
    )


@router.post("/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    session_id: SessionDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    llm_factory: LLMFactoryDep,
    user_key: UserGeminiKeyDep,
) -> ChatResponse:
    llm = llm_factory(body.provider, body.model, api_key=user_key)
    return RagPipeline(retriever, llm, settings).answer(session_id, body)


def _sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event['data'])}\n\n"


@router.post("/chat/stream")
def chat_stream(
    body: ChatRequest,
    session_id: SessionDep,
    retriever: RetrieverDep,
    settings: SettingsDep,
    llm_factory: LLMFactoryDep,
    user_key: UserGeminiKeyDep,
) -> StreamingResponse:
    """Server-Sent Events: `retrieved`, `token`*, `done` (authoritative answer) or `error`."""
    # Config errors (e.g. no Gemini key) surface as a normal HTTP error before streaming.
    llm = llm_factory(body.provider, body.model, api_key=user_key)
    pipeline = RagPipeline(retriever, llm, settings)

    def events() -> Iterator[str]:
        try:
            for event in pipeline.answer_stream(session_id, body):
                yield _sse(event)
        except AppError as exc:
            yield _sse({"event": "error", "data": {"code": exc.code, "message": exc.message}})
        except Exception:
            logger.exception("Streaming chat failed")
            yield _sse(
                {
                    "event": "error",
                    "data": {"code": "internal_error", "message": "Internal server error"},
                }
            )

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/providers/{name}/models", response_model=ProviderModels)
def provider_models(
    name: str, session_id: SessionDep, llm_factory: LLMFactoryDep, user_key: UserGeminiKeyDep
) -> ProviderModels:
    """Models the configured provider can serve (used by the model selector)."""
    if name not in ("ollama", "gemini"):
        raise NotFound("Unknown provider.")
    llm = llm_factory(name, api_key=user_key)
    return ProviderModels(provider=name, default_model=llm.model, models=llm.list_models())  # type: ignore[arg-type]
