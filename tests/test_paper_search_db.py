"""Fixture tests for the M4 search SQL (sql/search/*.sql) on a tiny LitSearch-shaped corpus.

They run in CITEHOP_TEST_DB_NAME (never DB_NAME). The fixture empties the LitSearch tables
there, loads 8 papers, adds vx_emb, and drops the index again at the end so
tests/test_schema.py still sees a table without a vector index.
"""

import math
import os

import numpy as np
import pytest

pytestmark = pytest.mark.db
pytest.importorskip("mariadb")

from citehop import paper_search as ps  # noqa: E402

# corpusid: (title, abstract, vector direction)
PAPERS = {
    1: ("Contrastive sentence embeddings", "zebra contrastive learning", {0: 1.0}),
    2: ("Siamese networks", "pairs of encoders", {0: 0.8, 1: 0.6}),
    3: ("Word vectors", "skip gram", {1: 1.0}),
    4: ("Survey of embeddings", "contrastive survey", {0: 0.6, 2: 0.8}),
    5: ("Graph neural networks", "message passing", {3: 1.0}),
    6: ("Transformers", "attention contrastive", {4: 1.0}),
    7: ("Optimisation", "adam", {5: 1.0}),
    8: ("Dropout", "regularisation", {6: 1.0}),
}
# citing -> cited: 1 cites 2, 2 cites 3, 4 cites 1, 6 cites 2, 7 cites 2, 8 cites 3
CITATIONS = [(1, 2), (2, 3), (4, 1), (6, 2), (7, 2), (8, 3)]
CLEAR = ["runs", "qrels", "queries", "concept_aliases", "paper_concepts", "concepts",
         "paper_authors", "authors", "emb_bge_base", "citations", "papers"]
# Author 100 wrote papers 1 and 8. Concept 50 (df 2) is in papers 1 and 7; concept 51 is only in
# paper 1 (df 1, no signal); concept 52 is in papers 1, 5 and 8 but is "too wide" in the
# K tests that set concept_max_df = 2.
AUTHORS = [(100, "Ada"), (101, "Bob")]
PAPER_AUTHORS = [(1, 100, 1), (8, 100, 1), (5, 101, 1)]
CONCEPTS = [(50, "contrastive loss", "method", 2), (51, "zebra set", "dataset", 1),
            (52, "deep learning", "method", 3)]
PAPER_CONCEPTS = [(1, 50), (7, 50), (1, 51), (1, 52), (5, 52), (8, 52)]


def unit(direction):
    v = np.zeros(768, dtype="<f4")
    for i, x in direction.items():
        v[i] = x
    return v / np.linalg.norm(v)


Q = unit({0: 1.0})  # the question points at paper 1


@pytest.fixture(scope="module")
def conn():
    from citehop.apply_sql import statements
    from citehop.db import configure, connect
    from citehop.load_vectors import INDEX_NAME, INDEX_SQL, has_index

    configure()
    test_db = os.getenv("CITEHOP_TEST_DB_NAME")
    if not test_db or test_db == os.getenv("DB_NAME", "citehop"):
        pytest.skip("set CITEHOP_TEST_DB_NAME to a dedicated, disposable database")
    sql = os.path.join(os.path.dirname(__file__), "..", "sql")
    with connect(database=test_db, timeout=60) as connection:
        cur = connection.cursor()
        for name in ("schema.sql", "kg_schema.sql"):
            for query in statements(open(os.path.join(sql, name), encoding="utf-8").read()):
                cur.execute(query)
        if has_index(cur):
            cur.execute(f"ALTER TABLE emb_bge_base DROP INDEX {INDEX_NAME}")
        for table in CLEAR:
            cur.execute(f"DELETE FROM {table}")
        # After a server crash InnoDB can reuse full-text document ids that are still on the
        # deleted list, which hides new rows. Rebuilding the empty table clears it (TRAPS.md).
        cur.execute("ALTER TABLE papers FORCE")
        cur.executemany("INSERT INTO papers (corpusid, title, abstract) VALUES (?, ?, ?)",
                        [(cid, t, a) for cid, (t, a, _) in PAPERS.items()])
        cur.executemany("INSERT INTO citations VALUES (?, ?)", CITATIONS)
        cur.execute("UPDATE papers p SET n_cited_by = "
                    "(SELECT COUNT(*) FROM citations c WHERE c.cited_id = p.corpusid)")
        cur.executemany("INSERT INTO emb_bge_base VALUES (?, ?)",
                        [(cid, unit(d).tobytes()) for cid, (_, _, d) in PAPERS.items()])
        cur.executemany("INSERT INTO authors VALUES (?, ?)", AUTHORS)
        cur.executemany("INSERT INTO paper_authors VALUES (?, ?, ?)", PAPER_AUTHORS)
        cur.executemany("INSERT INTO concepts VALUES (?, ?, ?, ?, ?)",
                        [(*row, unit({7: 1.0}).tobytes()) for row in CONCEPTS])
        cur.executemany("INSERT INTO paper_concepts (corpusid, concept_id, relation, evidence) "
                        "VALUES (?, ?, 'uses', 'quote')", PAPER_CONCEPTS)
        cur.execute(INDEX_SQL)
        connection.commit()
        from citehop.load_bm25 import build

        build(connection, log=lambda *_: None)
        yield connection
        cur.execute(f"ALTER TABLE emb_bge_base DROP INDEX {INDEX_NAME}")
        for table in CLEAR:
            cur.execute(f"DELETE FROM {table}")
        connection.commit()


def params(**overrides):
    base = ps.citehop_params(Q.tobytes(), 8, a=0.0, b=1.0, c=0.0, signal="expand", hops=1,
                             weighted=True, damp=False)
    base.update(q="zebra", depth=1, n_seeds=1, graph_cap=10)
    base.update(overrides)
    return base


def graph_of(connection, **overrides):
    rows = ps._rows(connection, "citehop", params(**overrides))
    return {row[0]: (row[4], row[2]) for row in rows}  # corpusid -> (graph, found_via)


def test_keyword_and_vector_steps(conn):
    assert [h.corpusid for h in ps.keyword("contrastive", 10, connection=conn)][:1] == [1]
    hits = ps.vector("q", 3, connection=conn, query_vector=Q)
    assert [h.corpusid for h in hits] == [1, 2, 4]
    assert hits[0].score == pytest.approx(1.0) and hits[1].score == pytest.approx(0.8)


def test_sql_rrf_matches_python_oracle(conn):
    for query in ("contrastive", "contrastive embeddings survey", "networks"):
        kw = [h.corpusid for h in ps.keyword(query, ps.DEPTH, connection=conn)]
        # vector.sql keeps the bare index shape (no tie-break); fused.sql ranks ties by id.
        hits = ps.vector(query, ps.DEPTH, connection=conn, query_vector=Q)
        vec = [h.corpusid for h in sorted(hits, key=lambda h: (-round(h.score, 6), h.corpusid))]
        oracle = ps.rrf_ids([("kw", kw), ("vec", vec)], 8)
        sql = ps.fused(query, 8, connection=conn, query_vector=Q)
        assert [h.corpusid for h in sql] == [cid for cid, _, _ in oracle]
        for hit, (_, score, via) in zip(sql, oracle, strict=True):
            assert hit.score == pytest.approx(score, rel=1e-9)
            assert set(hit.found_via) == set(via)


def test_proto_is_python_rrf_over_depth_50(conn):
    hits = ps.proto("contrastive", 5, connection=conn, query_vector=Q)
    assert hits[0].corpusid == 1 and set(hits[0].found_via) == {"kw", "vec"}


def test_walk_respects_hop_limit(conn):
    one = graph_of(conn, hops=1)
    two = graph_of(conn, hops=2)
    # Seed 1 cites 2 and is cited by 4: both are one hop away.
    assert one[2][0] > 0 and one[4][0] > 0
    # 3 (cited by 2) and 6, 7 (cite 2) are two hops away.
    assert 3 not in one or one[3][0] == 0
    assert two[3][0] > 0 and two[6][0] > 0 and two[7][0] > 0
    assert "cite" in two[3][1] and "kw" not in two[3][1]
    assert graph_of(conn, hops=0) == {1: (0.0, "kw,vec")}


def test_each_hop_halves_the_weight(conn):
    two = graph_of(conn, hops=2)
    assert two[2][0] == pytest.approx(1.0)  # max, one hop
    assert two[3][0] == pytest.approx(0.5)  # two hops: half
    assert two[6][0] == pytest.approx(0.5)


def test_weighted_seed_uses_similarity(conn):
    # Seed 2 by vector (similarity 0.8) through a query that only matches paper 2 by keyword.
    q2 = unit({0: 0.8, 1: 0.6})
    w = ps._rows(conn, "citehop", params(q="encoders", v=q2.tobytes(), hops=1))
    assert {row[0] for row in w} >= {1, 3, 6, 7}


def test_damping_divides_by_log_cited_by(conn):
    plain = graph_of(conn, hops=1, damp=0)
    damped = graph_of(conn, hops=1, damp=1)
    assert plain[2][0] == pytest.approx(plain[4][0])  # same raw support
    # n_cited_by: paper 2 is cited 3 times, paper 4 never.
    assert damped[2][0] / damped[4][0] == pytest.approx(math.log(2) / math.log(5))


def test_rerank_terms_are_scaled_and_weighted(conn):
    rows = ps._rows(conn, "citehop", params(a=0.7, b=0.2, c=0.1, hops=1))
    for _cid, score, _via, meaning, graph, popularity in rows:
        assert 0 <= meaning <= 1 and 0 <= graph <= 1 and 0 <= popularity <= 1
        assert score == pytest.approx(0.7 * meaning + 0.2 * graph + 0.1 * popularity)
    assert [r[1] for r in rows] == sorted((r[1] for r in rows), reverse=True)


def test_shared_references_and_cocitation(conn):
    shared = graph_of(conn, hops=0, expand=0, shared=1)   # who else cites what 1 cites (2)
    assert {cid for cid, (g, _) in shared.items() if g > 0} == {6, 7}
    cocited = graph_of(conn, hops=0, expand=0, cocited=1)  # cited next to 1 by 4: nothing
    assert all(g == 0 for g, _ in cocited.values())
    seed2 = params(q="encoders", v=unit({0: 0.8, 1: 0.6}).tobytes(), hops=0, expand=0,
                   cocited=1)
    rows = {r[0]: r[4] for r in ps._rows(conn, "citehop", seed2)}
    assert rows.get(3, 0) == 0 and rows.get(1, 0) == 0  # 1 and 3 are never cited with 2


def test_concept_expansion_weights_by_idf_and_skips_rare_and_wide(conn):
    only = graph_of(conn, hops=0, expand=0, concept=1, concept_max_df=2)
    reached = {cid for cid, (g, _) in only.items() if g > 0}
    assert reached == {7}                      # 51 has df 1, 52 is wider than max_df
    assert "concept" in only[7][1] and "cite" not in only[7][1]
    wide = graph_of(conn, hops=0, expand=0, concept=1, concept_max_df=3)
    # Seed weight 1 (similarity of paper 1). IDF: LOG(8 / 2) for paper 7, LOG(8 / 3) for 5, 8.
    raw7, raw5 = math.log(8 / 2), math.log(8 / 3)
    assert wide[7][0] == pytest.approx(1.0)
    assert wide[5][0] == pytest.approx(raw5 / raw7) and wide[8][0] == pytest.approx(raw5 / raw7)


def test_author_expansion_reaches_coauthored_papers(conn):
    only = graph_of(conn, hops=0, expand=0, author=1)
    assert {cid for cid, (g, _) in only.items() if g > 0} == {8}   # 5 is by another author
    assert only[8][1].endswith("author") and "cite" not in only[8][1]
    both = graph_of(conn, hops=1, author=1)
    assert "cite" in both[2][1] and "author" in both[8][1]


def test_configs_k_and_l_tag_their_signal(conn):
    k = ps.run_config("K", "zebra", 8, connection=conn, query_vector=Q)
    assert any("concept" in h.found_via for h in k)
    lhits = ps.run_config("L", "zebra", 8, connection=conn, query_vector=Q)
    assert any("author" in h.found_via for h in lhits)
    e = ps.run_config("E", "zebra", 8, connection=conn, query_vector=Q)
    assert not any({"concept", "author"} & set(h.found_via) for h in e)


class FakeReranker:
    """Scores a passage by how often it says "zebra"; stands in for the cross-encoder."""

    def __init__(self):
        self.calls = []

    def scores(self, query, passages):
        self.calls.append((query, passages))
        return [float(p.count("zebra")) for p in passages]


def bm25_oracle(query):
    from citehop import bm25

    rows, _ = bm25.postings([(cid, t, a) for cid, (t, a, _) in PAPERS.items()])
    terms = set(bm25.tokenize(query))
    total = {}
    for term, cid, w in rows:
        if term in terms:
            total[cid] = total.get(cid, 0.0) + w
    return sorted(total.items(), key=lambda x: (-x[1], x[0]))


def test_bm25_sql_matches_python(conn):
    for query in ("contrastive", "contrastive embeddings survey", "Siamese networks zebra"):
        hits = ps.bm25(query, 10, connection=conn)
        oracle = bm25_oracle(query)
        assert [h.corpusid for h in hits] == [cid for cid, _ in oracle]
        for hit, (_, score) in zip(hits, oracle, strict=True):
            assert hit.score == pytest.approx(score, rel=1e-5) and hit.found_via == ("kw",)
    assert ps.bm25("the of and", 10, connection=conn) == []


def test_bm25_loader_is_safe_to_rerun(conn):
    from citehop.load_bm25 import build

    first = build(conn, log=lambda *_: None)
    assert build(conn, log=lambda *_: None) == first
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM bm25_postings")
    assert cur.fetchone()[0] == first["postings"]
    cur.execute("SELECT n_docs FROM bm25_meta WHERE id = 1")
    assert cur.fetchone()[0] == len(PAPERS)


def test_bm25_builds_never_overlap(conn):
    from citehop.db import connect
    from citehop.load_bm25 import LOCK_NAME, BuildRunning, build

    with connect(database=os.getenv("CITEHOP_TEST_DB_NAME"), timeout=60) as other:
        cur = other.cursor()
        cur.execute("SELECT GET_LOCK(?, 0)", (LOCK_NAME,))
        assert cur.fetchone()[0] == 1
        with pytest.raises(BuildRunning):
            build(conn, log=lambda *_: None)
        cur.execute("SELECT RELEASE_LOCK(?)", (LOCK_NAME,))
        cur.fetchall()
    assert build(conn, log=lambda *_: None)["n_docs"] == len(PAPERS)


def test_fused_bm25_matches_python_rrf(conn):
    for query in ("contrastive", "contrastive embeddings survey", "networks"):
        kw = [h.corpusid for h in ps.bm25(query, ps.DEPTH, connection=conn)]
        hits = ps.vector(query, ps.DEPTH, connection=conn, query_vector=Q)
        vec = [h.corpusid for h in sorted(hits, key=lambda h: (-round(h.score, 6), h.corpusid))]
        oracle = ps.rrf_ids([("kw", kw), ("vec", vec)], 8)
        sql = ps.fused_bm25(query, 8, connection=conn, query_vector=Q)
        assert [h.corpusid for h in sql] == [cid for cid, _, _ in oracle]
        for hit, (_, score, via) in zip(sql, oracle, strict=True):
            assert hit.score == pytest.approx(score, rel=1e-9)
            assert set(hit.found_via) == set(via)


def test_rerank_blends_the_cross_encoder_order_with_fusion(conn):
    fake = FakeReranker()
    base = ps.fused_bm25("contrastive", 8, connection=conn, query_vector=Q)
    hits = ps.reranked("contrastive", 8, connection=conn, query_vector=Q, reranker=fake, pool=3)
    query, passages = fake.calls[0]
    assert query == "contrastive" and len(passages) == 3
    head = [h.corpusid for h in base[:3]]
    by_fake = sorted(head, key=lambda c: (-PAPERS[c][1].count("zebra"), c))
    expected = {}
    for rank, cid in enumerate(by_fake, 1):
        expected[cid] = ps.RERANK_WEIGHT / (ps.RRF_K + rank)
    for rank, h in enumerate(base, 1):
        expected[h.corpusid] = expected.get(h.corpusid, 0) + 1 / (ps.RRF_K + rank)
    order = sorted(expected, key=lambda c: (-expected[c], c))
    assert [h.corpusid for h in hits] == order
    assert hits[0].score == pytest.approx(expected[order[0]])
    assert {h.corpusid: h.found_via for h in hits} == {h.corpusid: h.found_via for h in base}


def test_run_config_covers_every_config(conn, monkeypatch):
    monkeypatch.setattr(ps, "_reranker", FakeReranker())
    for config in ps.CONFIGS:
        hits = ps.run_config(config, "contrastive", 5, connection=conn, query_vector=Q)
        assert hits and [h.rank for h in hits] == list(range(1, len(hits) + 1))


def test_explain_uses_both_indexes(conn):
    vec = ps.explain("vector", {"v": Q.tobytes(), "k": 5}, conn)
    assert any(row["key"] == "vx_emb" for row in vec)
    kw = ps.explain("keyword", {"q": "contrastive", "k": 5}, conn)
    assert any(row["key"] == "ft_title_abstract" and row["type"] == "fulltext" for row in kw)
    fused = ps.explain("fused", {"q": "contrastive", "v": Q.tobytes(), "depth": 5,
                                 "rrf_k": 60, "k": 5}, conn)
    keys = {row["key"] for row in fused}
    assert {"vx_emb", "ft_title_abstract"} <= keys


def test_grade_sql_matches_python_metrics(conn):
    from citehop import metrics
    from citehop.evaluate_papers import grade_sql

    cur = conn.cursor()
    cur.executemany("INSERT INTO queries VALUES (?, ?, ?, 'inline', 'dev')",
                    [(1, "q1", "specific"), (2, "q2", "broad"), (3, "q3", "specific")])
    cur.executemany("INSERT INTO qrels VALUES (?, ?)", [(1, 2), (1, 5), (2, 3), (3, 8)])
    runs = {1: [4, 2, 7, 1, 6, 5], 2: [1, 2, 4, 5, 6, 7, 8] + [3], 3: []}  # q3 found nothing
    cur.executemany("INSERT INTO runs VALUES ('T', ?, ?, ?, 1.0, 'vec')",
                    [(q, r, cid) for q, ids in runs.items() for r, cid in enumerate(ids, 1)])
    conn.commit()
    try:
        sql = grade_sql(conn, "dev")["T"]
        gold = {1: {2, 5}, 2: {3}, 3: {8}}
        py = metrics.summarize({q: (runs[q], gold[q]) for q in runs},
                               {1: "specific", 2: "broad", 3: "specific"})
        assert int(sql["queries"]) == 3
        for field in ("recall_at_5", "recall_at_20", "ndcg_at_10", "mrr"):
            assert float(sql[field]) == pytest.approx(py[field], abs=1e-12), field
        assert py["recall_at_5"] == pytest.approx(0.25)  # q1: 1 of 2 in top 5, q3: 0
    finally:
        for table in ("runs", "qrels", "queries"):
            cur.execute(f"DELETE FROM {table}")
        conn.commit()
