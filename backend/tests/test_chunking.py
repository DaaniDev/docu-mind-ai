import pytest

from app.chunking.chunker import chunk_pages
from app.chunking.models import ChunkingConfig, ChunkingStrategy
from app.chunking.strategies import fixed_spans, overlap_spans, sentence_chunk_spans
from app.ingestion.models import PageText

TEXT = " ".join(f"Sentence number {i} talks about topic {i}." for i in range(60))


def test_fixed_has_no_overlap_and_covers_text():
    spans = fixed_spans(TEXT, 200)
    assert all(e - s <= 200 for s, e in spans)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:], strict=False))


def test_overlap_chunks_share_text_and_respect_size():
    spans = overlap_spans(TEXT, 200, 50)
    assert len(spans) > 2
    assert all(e - s <= 200 for s, e in spans)
    assert any(b[0] < a[1] for a, b in zip(spans, spans[1:], strict=False))
    assert spans[-1][1] == len(TEXT.rstrip())


def test_overlap_makes_progress_on_text_without_spaces():
    text = "x" * 1000
    spans = overlap_spans(text, 100, 99)
    assert spans[-1][1] == 1000
    assert len(spans) < 1000


def test_sentence_chunks_end_on_sentence_boundaries():
    spans = sentence_chunk_spans(TEXT, 200, 0)
    assert len(spans) > 2
    for s, e in spans:
        assert e - s <= 200
        assert TEXT[s:e].rstrip().endswith(".")
        assert TEXT[s].isupper()


def test_sentence_overlap_repeats_last_sentence():
    spans = sentence_chunk_spans(TEXT, 200, 60)
    assert any(b[0] < a[1] for a, b in zip(spans, spans[1:], strict=False))


def test_sentence_strategy_splits_oversized_sentence():
    long_sentence = "word " * 200 + "end."
    spans = sentence_chunk_spans(long_sentence, 100, 10)
    assert len(spans) > 5
    assert all(e - s <= 100 for s, e in spans)


def test_sentence_strategy_does_not_emit_overlap_only_tail():
    spans = sentence_chunk_spans("Alpha one. Beta two. Gamma three.", 100, 50)
    assert spans == [(0, len("Alpha one. Beta two. Gamma three."))]


@pytest.mark.parametrize("strategy", list(ChunkingStrategy))
def test_chunk_pages_preserve_page_numbers_and_offsets(strategy):
    pages = [PageText(page_number=1, text=TEXT), PageText(page_number=2, text="Short page two.")]
    cfg = ChunkingConfig(strategy=strategy, chunk_size=300, overlap=40)
    chunks = chunk_pages(pages, "doc1", "f.pdf", cfg)
    assert {c.page for c in chunks} == {1, 2}
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    by_page = {p.page_number: p.text for p in pages}
    for c in chunks:
        assert c.text == by_page[c.page][c.start_char : c.end_char]
        assert c.doc_id == "doc1" and c.filename == "f.pdf"
    assert chunks[-1].text == "Short page two."


def test_empty_text_gives_no_chunks():
    pages = [PageText(page_number=None, text="")]
    for strategy in ChunkingStrategy:
        assert chunk_pages(pages, "d", "f.txt", ChunkingConfig(strategy=strategy)) == []


@pytest.mark.parametrize(("size", "overlap"), [(50, 0), (5000, 0), (200, 200), (200, -1)])
def test_invalid_config_rejected(size, overlap):
    with pytest.raises(ValueError):
        ChunkingConfig(chunk_size=size, overlap=overlap)


def test_count_chunks_matches_chunk_pages_for_every_strategy():
    from app.chunking.chunker import chunk_pages, count_chunks
    from app.chunking.models import ChunkingConfig, ChunkingStrategy
    from app.ingestion.models import PageText

    pages = [
        PageText(page_number=1, text="First sentence here. " * 60),
        PageText(page_number=2, text=""),
        PageText(page_number=3, text="Another page with different words. " * 45),
    ]
    for strategy in ChunkingStrategy:
        cfg = ChunkingConfig(strategy=strategy, chunk_size=300, overlap=50)
        assert count_chunks(pages, cfg) == len(chunk_pages(pages, "d" * 32, "f.txt", cfg))
