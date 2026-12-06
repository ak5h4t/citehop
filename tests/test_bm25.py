"""BM25 tokenizer and weights (citehop/bm25.py); no services."""

import json
import math

import pytest

from citehop import bm25


def test_tokenize_drops_stopwords_short_and_long_tokens():
    assert bm25.tokenize("Can you recommend PAPERS on the BERT-style pre-training of x?") == [
        "bert", "style", "pre", "training"]
    assert bm25.tokenize("a" * 49 + " ok") == ["ok"]
    assert bm25.tokenize(None) == []


def test_query_terms_are_distinct_json():
    assert json.loads(bm25.query_terms("graph graph neural networks")) == [
        "graph", "neural", "networks"]


def test_document_counts_the_title_twice():
    assert bm25.document("Graph nets", "graph") == ["graph", "nets", "graph", "nets", "graph"]


def test_postings_follow_the_bm25_formula():
    rows, stats = bm25.postings([(1, "zebra", "zebra horse"), (2, "horse", None)])
    assert stats["n_docs"] == 2 and stats["n_terms"] == 2
    lengths = {1: 4, 2: 2}  # title twice, then abstract
    avg = sum(lengths.values()) / 2
    weight = {(t, c): w for t, c, w in rows}

    def expected(tf, df, length):
        norm = bm25.K1 * (1 - bm25.B + bm25.B * length / avg)
        return math.log(1 + (2 - df + 0.5) / (df + 0.5)) * tf * (bm25.K1 + 1) / (tf + norm)

    assert weight[("zebra", 1)] == pytest.approx(expected(3, 1, 4))
    assert weight[("horse", 1)] == pytest.approx(expected(1, 2, 4))
    assert weight[("horse", 2)] == pytest.approx(expected(2, 2, 2))
    assert bm25.postings([]) == ([], {"n_docs": 0, "avg_len": 0.0, "n_terms": 0})
