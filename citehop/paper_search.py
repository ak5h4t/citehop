"""Paper search over LitSearch in MariaDB (cards #16 to #24).

Every ranking step is a SQL file in sql/search/, loaded once and run with bound parameters.
Python only embeds the question, picks a configuration and reads rows back.

    keyword(q)            config A   sql/search/keyword.sql
    vector(q)             config B   sql/search/vector.sql
    fused(q)              config C   sql/search/fused.sql (RRF in SQL)
    citehop(q, ...)       D to J     sql/search/citehop.sql (seeds, citation walk, rerank)
    proto(q)              config P   the prototype S01 recipe: keyword 50 + vector 50,
                                     fused in Python with rrf_ids (also the SQL test oracle)

Configs K (concepts) and L (authors) arrive with the knowledge graph (M6).
"""

from __future__ import annotations

import json
import time
from contextlib import nullcontext
from dataclasses import dataclass
from fractions import Fraction
from functools import cache
from pathlib import Path

from citehop.litsearch import REVISION as LITSEARCH_REVISION  # noqa: F401 (API corpus version)

SQL_DIR = Path(__file__).resolve().parents[1] / "sql" / "search"
MAX_K = 100
MAX_QUERY_CHARS = 1000
DEPTH = 100  # rows taken from keyword and meaning search before fusion
RRF_K = 60
N_SEEDS = 10
GRAPH_CAP = 200  # best graph-only papers added to the rerank candidates
PROTO_DEPTH = 50

# Untuned defaults from the design page; M7 tunes a, b, c and hops on dev only.
DEFAULT_WEIGHTS = {"a": 0.7, "b": 0.2, "c": 0.1}
CONFIGS = {
    "A": {"kind": "keyword", "about": "keyword only (MariaDB full-text)"},
    "B": {"kind": "vector", "about": "meaning only (HNSW, cosine)"},
    "C": {"kind": "fused", "about": "A + B fused with RRF in SQL"},
    "D": {"kind": "citehop", "about": "C + raw 1-hop neighbours",
          "signal": ("expand",), "hops": 1, "weighted": False, "damp": False},
    "E": {"kind": "citehop", "about": "C + weighted 1-hop",
          "signal": ("expand",), "hops": 1, "weighted": True, "damp": False},
    "F": {"kind": "citehop", "about": "E + fame damping",
          "signal": ("expand",), "hops": 1, "weighted": True, "damp": True},
    "G": {"kind": "citehop", "about": "E + shared references",
          "signal": ("expand", "shared"), "hops": 1, "weighted": True, "damp": False},
    "H": {"kind": "citehop", "about": "E + cited together",
          "signal": ("expand", "cocited"), "hops": 1, "weighted": True, "damp": False},
    "I": {"kind": "citehop", "about": "E at 2 hops",
          "signal": ("expand",), "hops": 2, "weighted": True, "damp": False},
    "J": {"kind": "citehop", "about": "E + popularity prior",
          "signal": ("expand",), "hops": 1, "weighted": True, "damp": False, "prior": True},
    "K": {"kind": "citehop", "about": "E + concept expansion (IDF-weighted)",
          "signal": ("expand", "concept"), "hops": 1, "weighted": True, "damp": False},
    "L": {"kind": "citehop", "about": "E + author expansion",
          "signal": ("expand", "author"), "hops": 1, "weighted": True, "damp": False},
    "P": {"kind": "proto", "about": "prototype S01: keyword 50 + vector 50, Python RRF"},
}
SIGNALS = ("expand", "shared", "cocited", "concept", "author")
CONCEPT_MAX_DF = 1000  # concepts in more papers than this are too wide for config K


class EmbedderUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class PaperHit:
    corpusid: int
    rank: int
    score: float
    found_via: tuple[str, ...]


@cache
def load_sql(name: str) -> str:
    """Text of sql/search/<name>.sql without comment lines."""
    text = (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))


def validate(query, k):
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty string")
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError(f"query exceeds {MAX_QUERY_CHARS} characters")
    if type(k) is not int or not 1 <= k <= MAX_K:
        raise ValueError(f"k must be an integer from 1 to {MAX_K}")
    return query.strip()


def to_bytes(vector) -> bytes:
    from citehop.load_vectors import to_bytes as checked

    return checked(vector)


_embed_query = None


def default_embed_query():
    """The pinned BGE query embedder (citehop/embed.py), loaded once per process."""
    global _embed_query
    if _embed_query is None:
        try:
            from citehop.embed import Embedder
        except ImportError as exc:
            raise EmbedderUnavailable(f"meaning search needs the ml extra: {exc}") from exc
        _embed_query = Embedder().embed_query
    return _embed_query


def query_embedder():
    """(embed_query, embedding_config) for the API: the pinned BGE model, loaded once."""
    return default_embed_query(), "bge_base"


def rrf_ids(lists, k, constant=RRF_K):
    """Python RRF over ranked corpusid lists, exact fractions, ties on corpusid.

    Returns [(corpusid, score, sources)]. This is config P and the oracle for fused.sql.
    """
    total, sources = {}, {}
    for name, ids in lists:
        for rank, cid in enumerate(ids, 1):
            total[cid] = total.get(cid, Fraction(0)) + Fraction(1, constant + rank)
            sources.setdefault(cid, []).append(name)
    ordered = sorted(total, key=lambda cid: (-total[cid], cid))[:k]
    return [(cid, float(total[cid]), tuple(sources[cid])) for cid in ordered]


def _rows(connection, name, params):
    cursor = connection.cursor()
    cursor.execute(load_sql(name), params)
    rows = cursor.fetchall()
    cursor.close()
    return rows


def _hits(rows, score_of, via_of):
    return [PaperHit(int(row[0]), rank, float(score_of(row)), via_of(row))
            for rank, row in enumerate(rows, 1)]


def _via(text):
    return tuple(text.split(",")) if text else ()


def citehop_params(vector, k, a=0.7, b=0.2, c=0.1, signal=("expand",), hops=1,
                   weighted=True, damp=True, prior=False):
    signal = (signal,) if isinstance(signal, str) else tuple(signal)
    if set(signal) - set(SIGNALS):
        raise ValueError(f"signal must be from {SIGNALS}")
    if type(hops) is not int or not 0 <= hops <= 2:
        raise ValueError("hops must be 0, 1 or 2")
    for name, weight in (("a", a), ("b", b), ("c", c)):
        if not 0 <= weight <= 1:
            raise ValueError(f"weight {name} must be between 0 and 1")
    return {"q": None, "v": vector, "depth": DEPTH, "rrf_k": RRF_K, "n_seeds": N_SEEDS,
            "weighted": int(weighted), "hops": hops, "expand": int("expand" in signal),
            "shared": int("shared" in signal), "cocited": int("cocited" in signal),
            "concept": int("concept" in signal), "concept_max_df": CONCEPT_MAX_DF,
            "author": int("author" in signal),
            "damp": int(damp), "graph_cap": GRAPH_CAP, "a": float(a), "b": float(b),
            "c": float(c) if prior else 0.0, "k": k}


def keyword(q, k=100, *, connection):
    rows = _rows(connection, "keyword", {"q": validate(q, k), "k": k})
    return _hits(rows, lambda r: r[1], lambda r: ("kw",))


def vector(q, k=100, *, connection, query_vector):
    validate(q, k)
    rows = _rows(connection, "vector", {"v": to_bytes(query_vector), "k": k})
    return _hits(rows, lambda r: 1 - r[1], lambda r: ("vec",))


def vector_exact(q, k=100, *, connection, query_vector):
    """Meaning search without the index: the ground truth for the index sweep."""
    validate(q, k)
    rows = _rows(connection, "vector_exact", {"v": to_bytes(query_vector), "k": k})
    return _hits(rows, lambda r: 1 - r[1], lambda r: ("vec",))


def fused(q, k=20, *, connection, query_vector):
    rows = _rows(connection, "fused", {"q": validate(q, k), "v": to_bytes(query_vector),
                                       "depth": DEPTH, "rrf_k": RRF_K, "k": k})
    return _hits(rows, lambda r: r[1], lambda r: _via(r[2]))


def citehop(q, a=0.7, b=0.2, c=0.1, signal="expand", hops=1, weighted=True, damp=True,
            prior=False, *, k=20, connection, query_vector):
    params = citehop_params(to_bytes(query_vector), k, a, b, c, signal, hops, weighted, damp,
                            prior)
    params["q"] = validate(q, k)
    rows = _rows(connection, "citehop", params)
    return _hits(rows, lambda r: r[1], lambda r: _via(r[2]))


def proto(q, k=20, *, connection, query_vector):
    """Config P: the prototype S01 recipe on the new tables (audit decision 11)."""
    kw = [h.corpusid for h in keyword(q, PROTO_DEPTH, connection=connection)]
    vec = [h.corpusid for h in vector(q, PROTO_DEPTH, connection=connection,
                                      query_vector=query_vector)]
    fusion = rrf_ids([("kw", kw), ("vec", vec)], min(k, PROTO_DEPTH))
    return [PaperHit(cid, rank, score, via) for rank, (cid, score, via) in enumerate(fusion, 1)]


def run_config(config, q, k=20, *, connection, query_vector=None, weights=None):
    """Hits for one named configuration (A to L, P)."""
    if config not in CONFIGS:
        raise ValueError(f"config must be one of {', '.join(CONFIGS)}")
    spec = CONFIGS[config]
    if spec["kind"] == "keyword":
        return keyword(q, k, connection=connection)
    if query_vector is None:
        query_vector = default_embed_query()(validate(q, k))
    if spec["kind"] == "vector":
        return vector(q, k, connection=connection, query_vector=query_vector)
    if spec["kind"] == "fused":
        return fused(q, k, connection=connection, query_vector=query_vector)
    if spec["kind"] == "proto":
        return proto(q, k, connection=connection, query_vector=query_vector)
    options = {key: spec[key] for key in ("signal", "hops", "weighted", "damp") if key in spec}
    return citehop(q, **{**DEFAULT_WEIGHTS, **(weights or {})}, **options,
                   prior=spec.get("prior", False), k=k, connection=connection,
                   query_vector=query_vector)


def explain(name, params, connection):
    """EXPLAIN rows as dicts for one SQL file with the given parameters."""
    cursor = connection.cursor(dictionary=True)
    cursor.execute("EXPLAIN " + load_sql(name), params)
    rows = cursor.fetchall()
    cursor.close()
    return rows


def details(connection, ids):
    """{corpusid: (title, abstract, year, n_cited_by)} for result display."""
    if not ids:
        return {}
    cursor = connection.cursor()
    cursor.execute("SELECT p.corpusid, p.title, p.abstract, p.year, p.n_cited_by "
                   "FROM JSON_TABLE(?, '$[*]' COLUMNS (id BIGINT PATH '$')) j "
                   "JOIN papers p ON p.corpusid = j.id", (json.dumps([int(i) for i in ids]),))
    rows = {row[0]: row[1:] for row in cursor.fetchall()}
    cursor.close()
    return rows


def search(q, config="E", k=10, *, connection=None, query_vector=None):
    """(hits, details, timing_ms) for the API. Opens a connection when none is given."""
    from citehop.db import connect

    started = time.perf_counter()
    with nullcontext(connection) if connection is not None else connect() as conn:
        hits = run_config(config, q, k, connection=conn, query_vector=query_vector)
        info = details(conn, [h.corpusid for h in hits])
    return hits, info, round((time.perf_counter() - started) * 1000, 1)
