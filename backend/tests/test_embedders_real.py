"""Real all-MiniLM-L6-v2 (downloads ~25 MB). Run with RUN_INTEGRATION=1."""

import os

import numpy as np
import pytest

pytestmark = pytest.mark.integration

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
SENTENCES = [
    "Employees may work remotely up to three days per week.",
    "Staff can work from home on some days each week.",
    "The quarterly revenue grew by twelve percent.",
    "Lost laptops must be reported to the IT service desk within 24 hours.",
]


@pytest.fixture(scope="module")
def onnx_vectors():
    if os.environ.get("RUN_INTEGRATION") != "1":
        pytest.skip("set RUN_INTEGRATION=1 (downloads the real model)")
    from app.embeddings.onnx_embedder import OnnxEmbedder

    e = OnnxEmbedder(MODEL)
    return e, e.embed(SENTENCES)


def test_onnx_model_embeds_by_meaning(onnx_vectors):
    e, v = onnx_vectors
    assert e.dimension == 384 and v.shape == (4, 384)
    assert np.allclose(np.linalg.norm(v, axis=1), 1, atol=1e-4)
    assert v[0] @ v[1] > v[0] @ v[2]  # paraphrases are closer than an unrelated sentence


def test_8bit_onnx_matches_pytorch_full_precision(onnx_vectors):
    """The quality check for the 8-bit model: needs requirements-torch.txt as well."""
    pytest.importorskip("sentence_transformers")
    from app.embeddings.sentence_transformer import SentenceTransformerEmbedder

    _, fast = onnx_vectors
    full = SentenceTransformerEmbedder(MODEL).embed(SENTENCES)
    cosine = (fast * full).sum(axis=1)
    assert cosine.min() > 0.98, cosine
