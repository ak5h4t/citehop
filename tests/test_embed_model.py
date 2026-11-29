"""Real-model checks for the pinned BGE embedder (marker `model`; needs the ml extra)."""

import math

import pytest

from citehop.embed import DIMENSIONS, MAX_INPUT_TOKENS, ModelLimitError

pytestmark = pytest.mark.model
pytest.importorskip("transformers")


@pytest.fixture(scope="module")
def embedder():
    from citehop.embed import Embedder

    return Embedder()


def test_real_model_limit_is_enforced_not_truncated(embedder):
    text = "word " * (MAX_INPUT_TOKENS + 10)
    assert embedder.input_length(text) > MAX_INPUT_TOKENS
    with pytest.raises(ModelLimitError):
        embedder.embed([text])


def test_vectors_are_finite_normalized_and_deterministic(embedder):
    a, b = embedder.embed(["contrastive sentence embeddings", "graph neural networks"])
    assert len(a) == DIMENSIONS and all(math.isfinite(x) for x in a)
    assert sum(x * x for x in a) == pytest.approx(1.0, abs=1e-5)
    assert embedder.embed(["contrastive sentence embeddings"])[0] == pytest.approx(a, abs=1e-6)
    assert a != b
    query = embedder.embed_query("contrastive sentence embeddings")
    assert query != pytest.approx(a, abs=1e-6)  # the query instruction changes the input
