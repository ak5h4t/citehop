"""BM25 for keyword search, stored in MariaDB (bm25_postings) and scored in SQL.

MariaDB FULLTEXT in natural language mode is not BM25 and ranks long questions poorly
(dev Recall@5 0.25 against 0.545 for BM25; docs/RESULTS.md). The loader writes one row per
(term, paper) with its full BM25 weight, so a search is one indexed lookup per query term and
a SUM (sql/search/bm25.sql). The loader and the query use this tokenizer, so they always match.

    weight(t, d) = idf(t) * tf * (K1 + 1) / (tf + K1 * (1 - B + B * len(d) / avg_len))
    idf(t)       = ln(1 + (N - df + 0.5) / (df + 0.5))

A paper's text is its title twice, then its abstract (titles are short and say the most).
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter

K1 = 1.2
B = 0.75
MAX_TERM = 48  # longer tokens are skipped (column width)
MAX_QUERY_TERMS = 64

# English function words, plus words that every LitSearch question uses ("papers", "work").
STOPWORDS = frozenset("""
a about above after again against all am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have
having he her here hers him his how i if in into is it its itself just me more most my no nor not
now of off on once only or other our out over own same she should so some such than that the their
them then there these they this those through to too under until up very was we were what when where
which while who whom why will with would you your
paper papers work works study studies research approach approaches method methods propose proposed
use used using recommend suggest find looking look literature
""".split())

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str | None) -> list[str]:
    return [w for w in _TOKEN.findall((text or "").lower())
            if len(w) > 1 and len(w) <= MAX_TERM and w not in STOPWORDS]


def document(title: str | None, abstract: str | None) -> list[str]:
    return tokenize(f"{title or ''} {title or ''} {abstract or ''}")


def query_terms(query: str) -> str:
    """The distinct query terms as a JSON array, bound into sql/search/bm25.sql."""
    terms = list(dict.fromkeys(tokenize(query)))[:MAX_QUERY_TERMS]
    return json.dumps(terms)


def idf(n_docs: int, df: int) -> float:
    return math.log(1 + (n_docs - df + 0.5) / (df + 0.5))


def postings(papers):
    """(term, corpusid, weight) for every term of every paper. papers: (corpusid, title,
    abstract) rows. Returns (rows, stats)."""
    docs = [(int(cid), Counter(document(title, abstract))) for cid, title, abstract in papers]
    n_docs = len(docs)
    if not n_docs:
        return [], {"n_docs": 0, "avg_len": 0.0, "n_terms": 0}
    lengths = {cid: sum(tf.values()) for cid, tf in docs}
    avg_len = sum(lengths.values()) / n_docs or 1.0
    df = Counter(term for _, tf in docs for term in tf)
    rows = []
    for cid, tf in docs:
        norm = K1 * (1 - B + B * lengths[cid] / avg_len)
        for term, count in tf.items():
            rows.append((term, cid, idf(n_docs, df[term]) * count * (K1 + 1) / (count + norm)))
    return rows, {"n_docs": n_docs, "avg_len": avg_len, "n_terms": len(df)}
