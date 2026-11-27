"""Turns parsed pages into Chunk objects, preserving document and page metadata."""

from app.chunking.models import Chunk, ChunkingConfig, ChunkingStrategy
from app.chunking.strategies import (
    Span,
    fixed_spans,
    overlap_spans,
    sentence_chunk_spans,
)
from app.ingestion.models import PageText


def _spans_for(text: str, config: ChunkingConfig) -> list[Span]:
    if config.strategy is ChunkingStrategy.FIXED:
        return fixed_spans(text, config.chunk_size)
    if config.strategy is ChunkingStrategy.OVERLAP:
        return overlap_spans(text, config.chunk_size, config.overlap)
    return sentence_chunk_spans(text, config.chunk_size, config.overlap)


def count_chunks(pages: list[PageText], config: ChunkingConfig) -> int:
    """How many chunks chunk_pages would produce, without building them (cheap on memory)."""
    return sum(sum(1 for _ in _spans_for(page.text, config)) for page in pages)


def chunk_pages(
    pages: list[PageText], doc_id: str, filename: str, config: ChunkingConfig
) -> list[Chunk]:
    """Chunk each page independently so every chunk keeps an exact page number."""
    chunks: list[Chunk] = []
    for page in pages:
        for start, end in _spans_for(page.text, config):
            idx = len(chunks)
            chunks.append(
                Chunk(
                    id=f"{doc_id}:{idx}",
                    doc_id=doc_id,
                    filename=filename,
                    page=page.page_number,
                    chunk_index=idx,
                    text=page.text[start:end],
                    start_char=start,
                    end_char=end,
                    strategy=config.strategy,
                )
            )
    return chunks
