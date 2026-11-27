"""Chunking strategies. All return (start, end) spans into the page text."""

import re

Span = tuple[int, int]

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n{2,}")


def _trim(text: str, start: int, end: int) -> Span | None:
    piece = text[start:end]
    stripped = piece.strip()
    if not stripped:
        return None
    lead = len(piece) - len(piece.lstrip())
    return start + lead, start + lead + len(stripped)


def fixed_spans(text: str, size: int) -> list[Span]:
    spans = (_trim(text, i, i + size) for i in range(0, len(text), size))
    return [s for s in spans if s]


def overlap_spans(text: str, size: int, overlap: int) -> list[Span]:
    spans: list[Span] = []
    n = len(text)
    start = 0
    while start < n:
        end = min(start + size, n)
        if end < n:  # prefer to cut at whitespace in the back half of the window
            cut = max(
                text.rfind(" ", start + size // 2, end), text.rfind("\n", start + size // 2, end)
            )
            if cut != -1:
                end = cut
        if span := _trim(text, start, end):
            spans.append(span)
        if end >= n:
            break
        nxt = max(end - overlap, start + 1)  # guarantees forward progress
        space = text.find(" ", nxt, end)  # snap the next start to a word start
        start = space + 1 if space != -1 else nxt
    return spans


def sentence_spans(text: str) -> list[Span]:
    spans: list[Span] = []
    last = 0
    for m in _SENTENCE_BOUNDARY.finditer(text):
        if m.start() > last:
            spans.append((last, m.start()))
        last = m.end()
    if last < len(text):
        spans.append((last, len(text)))
    return spans


def sentence_chunk_spans(text: str, size: int, overlap: int) -> list[Span]:
    """Pack whole sentences up to `size`; carry trailing sentences (<= `overlap`) forward."""
    out: list[Span] = []
    cur: list[Span] = []
    fresh = False  # does `cur` contain sentences not yet emitted?

    def flush() -> None:
        nonlocal fresh
        if cur and fresh:
            out.append((cur[0][0], cur[-1][1]))
        fresh = False

    for sent in sentence_spans(text):
        if sent[1] - sent[0] > size:  # a single sentence larger than a chunk
            flush()
            cur = []
            base = sent[0]
            for s, e in overlap_spans(text[sent[0] : sent[1]], size, overlap):
                out.append((base + s, base + e))
            continue
        if cur and sent[1] - cur[0][0] > size:
            flush()
            tail: list[Span] = []
            for prev in reversed(cur):
                if cur[-1][1] - prev[0] <= overlap:
                    tail.insert(0, prev)
                else:
                    break
            if tail and sent[1] - tail[0][0] > size:
                tail = []
            cur = tail
        cur.append(sent)
        fresh = True
    flush()
    return out
