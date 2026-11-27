"""RAG orchestration: (rewrite) -> retrieve -> guard -> generate -> cite. Blocking and streaming."""

import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

from app.core.config import Settings
from app.generation.base import ChatMessage, LLMProvider
from app.generation.citations import extract_citations, is_not_found
from app.generation.prompts import (
    NO_DOCUMENTS_ANSWER,
    NOT_FOUND_ANSWER,
    build_answer_messages,
    build_condense_messages,
    select_context,
)
from app.retrieval.semantic import RetrievalResult, SemanticRetriever
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    DebugInfo,
    Latency,
    RetrievedChunk,
    Source,
)
from app.vectorstore.faiss_store import ScoredChunk

logger = logging.getLogger(__name__)


def to_retrieved(hits: list[ScoredChunk]) -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            rank=i,
            score=round(h.score, 4),
            chunk_id=h.chunk.id,
            doc_id=h.chunk.doc_id,
            filename=h.chunk.filename,
            page=h.chunk.page,
            text=h.chunk.text,
        )
        for i, h in enumerate(hits, start=1)
    ]


@dataclass
class _Prepared:
    question: str
    rewritten: bool
    result: RetrievalResult
    top_k: int
    threshold: float
    t_start: float
    latency: Latency
    context: list[ScoredChunk] = field(default_factory=list)
    messages: list[ChatMessage] = field(default_factory=list)
    early: str | None = None  # static answer when the LLM must not be called


class RagPipeline:
    def __init__(self, retriever: SemanticRetriever, llm: LLMProvider, settings: Settings) -> None:
        self.retriever = retriever
        self.llm = llm
        self.settings = settings

    # ---- steps
    def _standalone_question(self, req: ChatRequest) -> tuple[str, float, bool]:
        """Rewrite a follow-up into a standalone question. Returns (question, ms, rewritten)."""
        history = req.history[-self.settings.max_history_messages :] if req.history else []
        if not history:
            return req.question, 0.0, False
        t0 = time.perf_counter()
        try:
            raw = self.llm.generate(
                build_condense_messages(req.question, history), temperature=0.0, max_tokens=128
            ).text
        except Exception:
            logger.exception("Question rewriting failed; using the original question")
            return req.question, (time.perf_counter() - t0) * 1000, False
        ms = (time.perf_counter() - t0) * 1000
        lines = raw.strip().strip("\"'").splitlines()
        rewritten = lines[0].strip() if lines else ""
        if not rewritten or len(rewritten) > 500:
            return req.question, ms, False
        # Report a rewrite only when the question actually changed.
        changed = " ".join(rewritten.lower().split()) != " ".join(req.question.lower().split())
        return rewritten, ms, changed

    def _prepare(self, session_id: str, req: ChatRequest) -> _Prepared:
        t_start = time.perf_counter()
        top_k = req.top_k or self.settings.default_top_k
        threshold = self.settings.default_threshold if req.threshold is None else req.threshold
        latency = Latency()

        question, latency.condense_ms, rewritten = self._standalone_question(req)
        result = self.retriever.retrieve(
            session_id, question, top_k, threshold, set(req.doc_ids) if req.doc_ids else None
        )
        latency.embed_ms, latency.search_ms = result.embed_ms, result.search_ms
        prep = _Prepared(question, rewritten, result, top_k, threshold, t_start, latency)

        # Hallucination guard: nothing relevant retrieved -> never call the LLM.
        if result.index_empty:
            prep.early = NO_DOCUMENTS_ANSWER
        elif not result.hits:
            prep.early = NOT_FOUND_ANSWER
        else:
            prep.context = select_context(result.hits, self.settings.max_context_chars)
            prep.messages = build_answer_messages(question, prep.context)
        return prep

    def _sources(self, prep: _Prepared, shown: list[int], cited: set[int]) -> list[Source]:
        out = []
        for i in shown:
            hit = prep.context[i - 1]
            out.append(
                Source(
                    index=i,
                    chunk_id=hit.chunk.id,
                    doc_id=hit.chunk.doc_id,
                    filename=hit.chunk.filename,
                    page=hit.chunk.page,
                    score=round(hit.score, 4),
                    excerpt=hit.chunk.text,
                    cited=i in cited,
                )
            )
        return out

    def _response(
        self,
        prep: _Prepared,
        req: ChatRequest,
        answer: str,
        grounded: bool,
        sources: list[Source],
        model: str | None = None,
    ) -> ChatResponse:
        prep.latency.total_ms = (time.perf_counter() - prep.t_start) * 1000
        debug = None
        if req.debug:
            debug = DebugInfo(
                retrieved=to_retrieved(prep.result.hits),
                context_chunks_used=len(prep.context),
                prompt_chars=sum(len(m.content) for m in prep.messages),
                threshold=prep.threshold,
                top_k=prep.top_k,
            )
        return ChatResponse(
            answer=answer,
            grounded=grounded,
            sources=sources,
            standalone_question=prep.question if prep.rewritten else None,
            provider=self.llm.name if model else None,
            model=model,
            latency=prep.latency,
            debug=debug,
        )

    def _finalize(self, prep: _Prepared, req: ChatRequest, text: str, model: str) -> ChatResponse:
        text = text.strip()
        if not text or is_not_found(text):
            return self._response(prep, req, NOT_FOUND_ANSWER, False, [], model)
        cited = extract_citations(text, len(prep.context))
        shown = cited or list(range(1, len(prep.context) + 1))  # no valid citations: show all
        return self._response(prep, req, text, True, self._sources(prep, shown, set(cited)), model)

    # ---- public API
    def answer(self, session_id: str, req: ChatRequest) -> ChatResponse:
        prep = self._prepare(session_id, req)
        if prep.early is not None:
            return self._response(prep, req, prep.early, False, [])
        t_gen = time.perf_counter()
        completion = self.llm.generate(prep.messages)
        prep.latency.generation_ms = (time.perf_counter() - t_gen) * 1000
        return self._finalize(prep, req, completion.text, completion.model)

    def answer_stream(self, session_id: str, req: ChatRequest) -> Iterator[dict]:
        """Yield events: `retrieved` (candidate sources), `token`*, then `done` (authoritative)."""
        prep = self._prepare(session_id, req)
        if prep.early is not None:
            done = self._response(prep, req, prep.early, False, [])
            yield {"event": "done", "data": done.model_dump(mode="json")}
            return

        candidates = self._sources(prep, list(range(1, len(prep.context) + 1)), set())
        yield {
            "event": "retrieved",
            "data": {
                "sources": [s.model_dump(mode="json") for s in candidates],
                "standalone_question": prep.question if prep.rewritten else None,
            },
        }
        parts: list[str] = []
        t_gen = time.perf_counter()
        for delta in self.llm.stream(prep.messages):
            parts.append(delta)
            yield {"event": "token", "data": {"text": delta}}
        prep.latency.generation_ms = (time.perf_counter() - t_gen) * 1000
        final = self._finalize(prep, req, "".join(parts), self.llm.model)
        yield {"event": "done", "data": final.model_dump(mode="json")}
