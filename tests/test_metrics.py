"""Hand-scored checks for citehop/metrics.py (card #19)."""

import math

import pytest

from citehop import metrics


def test_recall_counts_gold_in_top_k():
    assert metrics.recall_at([5, 1, 9, 2], {1, 2}, 2) == 0.5
    assert metrics.recall_at([5, 1, 9, 2], {1, 2}, 4) == 1.0
    assert metrics.recall_at([], {1}, 5) == 0.0


def test_ndcg_by_hand():
    # gold at ranks 2 and 4 of 2 gold: DCG = 1/log2(3) + 1/log2(5), IDCG = 1 + 1/log2(3)
    expected = (1 / math.log2(3) + 1 / math.log2(5)) / (1 + 1 / math.log2(3))
    assert metrics.ndcg_at([7, 1, 8, 2], {1, 2}) == pytest.approx(expected)
    assert metrics.ndcg_at([1, 2], {1, 2}) == pytest.approx(1.0)
    assert metrics.ndcg_at([0] * 10 + [1], {1}) == 0.0  # rank 11 is outside @10


def test_ideal_dcg_caps_at_k():
    gold = set(range(12))
    assert metrics.ndcg_at(list(range(10)), gold) == pytest.approx(1.0)


def test_mrr_uses_first_gold():
    assert metrics.mrr([4, 3, 1, 2], {1, 2}) == pytest.approx(1 / 3)
    assert metrics.mrr([4, 3], {1}) == 0.0


def test_empty_gold_is_an_error():
    with pytest.raises(ValueError):
        metrics.recall_at([1], set(), 5)


def test_summarize_splits_specific_and_broad():
    results = {1: ([10, 11], {10}), 2: ([12] + [0] * 19 + [13], {13, 14})}
    out = metrics.summarize(results, {1: "specific", 2: "broad"})
    assert out["recall_at_5"] == 1.0
    assert out["recall_at_20"] == 0.0  # 13 is at rank 21
    assert out["mrr"] == pytest.approx((1 + 1 / 21) / 2)
    assert out["queries"] == 2 and out["specific"] == 1 and out["broad"] == 1
