from enum import Enum

from pydantic import BaseModel, model_validator


class ChunkingStrategy(str, Enum):
    FIXED = "fixed"  # contiguous windows of N characters, no overlap
    OVERLAP = "overlap"  # sliding windows with overlap, snapped to word boundaries
    SENTENCE = "sentence"  # whole sentences packed up to N characters


class ChunkingConfig(BaseModel):
    strategy: ChunkingStrategy = ChunkingStrategy.SENTENCE
    chunk_size: int = 800
    overlap: int = 120

    @model_validator(mode="after")
    def _check(self) -> "ChunkingConfig":
        if not 100 <= self.chunk_size <= 4000:
            raise ValueError("chunk_size must be between 100 and 4000")
        if not 0 <= self.overlap < self.chunk_size:
            raise ValueError("overlap must be >= 0 and smaller than chunk_size")
        return self


class Chunk(BaseModel):
    id: str
    doc_id: str
    filename: str
    page: int | None
    chunk_index: int
    text: str
    start_char: int  # offsets are relative to the page text
    end_char: int
    strategy: ChunkingStrategy
