import numpy as np

from app.embeddings.cache import EmbeddingCache
from app.embeddings.service import EmbeddingService
from tests.fakes import HashingEmbedder


def make_service(tmp_path, embedder=None, name="test/hashing-embedder"):
    embedder = embedder or HashingEmbedder(model_name=name)
    return embedder, EmbeddingService(embedder, EmbeddingCache(tmp_path / "c.sqlite", name))


def test_fake_embedder_is_normalised_and_similarity_reflects_overlap():
    e = HashingEmbedder()
    v = e.embed(["cats chase mice", "cats chase mice quickly", "quantum chromodynamics"])
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-5)
    assert v[0] @ v[1] > v[0] @ v[2]


def test_cache_hits_on_second_call(tmp_path):
    emb, svc = make_service(tmp_path)
    first = svc.embed(["alpha beta", "gamma delta"])
    assert (first.cache_hits, first.cache_misses) == (0, 2)
    second = svc.embed(["alpha beta", "gamma delta"])
    assert (second.cache_hits, second.cache_misses) == (2, 0)
    assert emb.calls == 1
    assert np.array_equal(first.vectors, second.vectors)


def test_mixed_hits_and_misses_keep_order(tmp_path):
    emb, svc = make_service(tmp_path)
    svc.embed(["one", "three"])
    res = svc.embed(["one", "two", "three"])
    assert (res.cache_hits, res.cache_misses) == (2, 1)
    assert np.allclose(res.vectors, emb.embed(["one", "two", "three"]))


def test_duplicates_in_a_batch_are_embedded_once(tmp_path):
    emb, svc = make_service(tmp_path)
    res = svc.embed(["same text", "same text", "same text"])
    assert emb.texts_embedded == 1
    assert res.vectors.shape == (3, 128)
    assert res.cache_misses == 3


def test_cache_persists_across_instances(tmp_path):
    _, svc1 = make_service(tmp_path)
    svc1.embed(["persist me"])
    emb2, svc2 = make_service(tmp_path)
    res = svc2.embed(["persist me"])
    assert res.cache_hits == 1 and emb2.calls == 0


def test_cache_is_model_specific(tmp_path):
    _, svc_a = make_service(tmp_path, name="model-a")
    svc_a.embed(["shared text"])
    emb_b, svc_b = make_service(tmp_path, name="model-b")
    assert svc_b.embed(["shared text"]).cache_hits == 0
    assert emb_b.calls == 1


def test_empty_input(tmp_path):
    _, svc = make_service(tmp_path)
    res = svc.embed([])
    assert res.vectors.shape == (0, 128)


def test_large_batch_exceeding_sqlite_variable_limit(tmp_path):
    _, svc = make_service(tmp_path)
    texts = [f"document number {i}" for i in range(1200)]
    svc.embed(texts)
    assert svc.embed(texts).cache_hits == 1200
