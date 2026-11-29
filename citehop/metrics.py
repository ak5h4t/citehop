"""Retrieval metrics for LitSearch (card #19). Binary relevance from qrels.

    recall_at(ranked, gold, k)   share of the gold papers in the top k
    ndcg_at(ranked, gold, k)     DCG with gain 1 and discount 1 / log2(rank + 1), over the ideal
    mrr(ranked, gold)            1 / rank of the first gold paper in the list, else 0

The headline numbers follow the LitSearch paper: Recall@5 on specific questions and Recall@20
on broad ones. nDCG@10 and MRR are reported over all questions. sql/grade.sql computes the
same numbers from the runs table; tests/test_metrics.py checks both by hand.
"""

import math

SPECIFIC_K, BROAD_K, NDCG_K = 5, 20, 10


def recall_at(ranked, gold, k):
    gold = set(gold)
    if not gold:
        raise ValueError("a question needs at least one gold paper")
    return len(gold.intersection(ranked[:k])) / len(gold)


def ndcg_at(ranked, gold, k=NDCG_K):
    gold = set(gold)
    if not gold:
        raise ValueError("a question needs at least one gold paper")
    dcg = sum(1 / math.log2(rank + 1) for rank, cid in enumerate(ranked[:k], 1) if cid in gold)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(len(gold), k) + 1))
    return dcg / ideal


def mrr(ranked, gold):
    gold = set(gold)
    return next((1 / rank for rank, cid in enumerate(ranked, 1) if cid in gold), 0.0)


def summarize(results, kinds):
    """Mean metrics from {query_id: (ranked ids, gold ids)} and {query_id: kind}.

    Returns recall_at_5 (specific), recall_at_20 (broad), ndcg_at_10, mrr, and the counts.
    """
    specific = [qid for qid in results if kinds[qid] == "specific"]
    broad = [qid for qid in results if kinds[qid] == "broad"]

    def mean(values):
        values = list(values)
        return sum(values) / len(values) if values else None

    return {
        "queries": len(results), "specific": len(specific), "broad": len(broad),
        "recall_at_5": mean(recall_at(*results[q], SPECIFIC_K) for q in specific),
        "recall_at_20": mean(recall_at(*results[q], BROAD_K) for q in broad),
        "ndcg_at_10": mean(ndcg_at(*results[q]) for q in results),
        "mrr": mean(mrr(*results[q]) for q in results),
    }
