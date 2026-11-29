"""Unit tests for the shared run helpers in citehop/evaluate.py."""

from citehop import evaluate


def test_latency_median_p95_and_null_when_empty():
    assert evaluate.latency([3, 1, 2, None]) == {"n": 3, "unit": "ms", "median": 2, "p95": 3}
    assert evaluate.latency([]) == {"n": 0, "unit": "ms", "median": None, "p95": None}
    assert evaluate.percentile(list(range(1, 101)), 95) == 95


def test_mean_and_git_state_shape():
    assert evaluate.mean([1, 2]) == 1.5 and evaluate.mean([]) is None
    state = evaluate.git_state()
    assert set(state) == {"commit", "dirty"}
