"""The ONNX engine's own logic, against a tiny real ONNX model built in the test.

The tiny model maps each token to a fixed vector (an embedding lookup), so the expected
sentence vectors can be computed by hand: mean over real tokens, then L2-normalised.
"""

import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from app.core.config import Settings
from app.core.errors import ServiceUnavailable
from app.embeddings.factory import embedder_for
from app.embeddings.onnx_embedder import OnnxEmbedder, default_onnx_file

VOCAB = {"[PAD]": 0, "[UNK]": 1, "hello": 2, "world": 3, "faiss": 4, "vectors": 5}
TABLE = np.array(
    [
        [9, 9, 9, 9],  # [PAD]: must never leak into a sentence vector
        [0, 0, 0, 1],
        [1, 0, 0, 0],
        [0, 1, 0, 0],
        [0, 0, 1, 0],
        [1, 1, 0, 0],
    ],
    dtype=np.float32,
)


def build_model(directory, with_token_types=True):
    tok = Tokenizer(WordLevel(VOCAB, unk_token="[UNK]"))
    tok.pre_tokenizer = Whitespace()
    tok.save(str(directory / "tokenizer.json"))

    def ids(name):
        return helper.make_tensor_value_info(name, TensorProto.INT64, ["batch", "tokens"])

    inputs = [ids("input_ids"), ids("attention_mask")]
    if with_token_types:
        inputs.append(ids("token_type_ids"))
    graph = helper.make_graph(
        [helper.make_node("Gather", ["table", "input_ids"], ["last_hidden_state"], axis=0)],
        "lookup",
        inputs,
        [helper.make_tensor_value_info("last_hidden_state", TensorProto.FLOAT, None)],
        initializer=[helper.make_tensor("table", TensorProto.FLOAT, TABLE.shape, TABLE.ravel())],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    model.ir_version = 8
    (directory / "onnx").mkdir(exist_ok=True)
    onnx.save(model, str(directory / "onnx" / "model.onnx"))
    return directory


def expected(*tokens):
    v = TABLE[[VOCAB[t] for t in tokens]].mean(axis=0)
    return v / np.linalg.norm(v)


@pytest.fixture
def embedder(tmp_path):
    return OnnxEmbedder(str(build_model(tmp_path)), "onnx/model.onnx", batch_size=2)


def test_mean_pooling_and_normalisation_match_hand_computed_vectors(embedder):
    v = embedder.embed(["hello world", "faiss"])
    assert v.dtype == np.float32 and v.shape == (2, 4)
    assert np.allclose(v[0], expected("hello", "world"))
    assert np.allclose(v[1], expected("faiss"))
    assert embedder.dimension == 4


def test_padding_never_changes_a_vector(embedder):
    # Batched with a longer text, "hello" gets padded; it must equal "hello" on its own.
    alone = embedder.embed(["hello"])[0]
    padded = embedder.embed(["hello world faiss vectors", "hello"])[1]
    assert np.allclose(alone, padded)


def test_output_order_follows_input_order_despite_length_sorting(embedder):
    texts = ["faiss vectors hello world", "hello", "world faiss", "vectors", "hello world"]
    batched = embedder.embed(texts)
    for i, t in enumerate(texts):
        assert np.allclose(batched[i], embedder.embed([t])[0])


def test_empty_input_and_models_without_token_type_ids(tmp_path):
    e = OnnxEmbedder(str(build_model(tmp_path, with_token_types=False)), "onnx/model.onnx")
    assert e.embed([]).shape == (0, 4)
    assert np.allclose(e.embed(["world"])[0], expected("world"))


def test_missing_model_file_is_a_clear_error(tmp_path):
    e = OnnxEmbedder(str(build_model(tmp_path)), "onnx/nope.onnx")
    with pytest.raises(ServiceUnavailable, match="not found"):
        e.embed(["hello"])


def test_default_file_is_the_official_8bit_export_for_the_cpu():
    assert default_onnx_file("aarch64") == "onnx/model_qint8_arm64.onnx"
    assert default_onnx_file("arm64") == "onnx/model_qint8_arm64.onnx"
    assert default_onnx_file("x86_64") == "onnx/model_quint8_avx2.onnx"
    assert default_onnx_file("AMD64") == "onnx/model_quint8_avx2.onnx"


def test_factory_picks_the_engine_and_reuses_instances(tmp_path):
    s = Settings(_env_file=None, embedding_model="m-onnx", data_dir=tmp_path)
    assert isinstance(embedder_for(s), OnnxEmbedder)
    assert embedder_for(s) is embedder_for(s)
    torch_s = Settings(_env_file=None, embedding_backend="sentence-transformers", data_dir=tmp_path)
    assert type(embedder_for(torch_s)).__name__ == "SentenceTransformerEmbedder"
