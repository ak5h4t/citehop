"""Fixture tests for sql/graph/*.sql and citehop/papers.py on a tiny LitSearch-shaped graph.

They run in CITEHOP_TEST_DB_NAME (never DB_NAME) and empty the LitSearch tables there.
"""

import os

import numpy as np
import pytest

pytestmark = pytest.mark.db
pytest.importorskip("mariadb")

from citehop import papers  # noqa: E402

PAPERS = [(1, "Seed paper", "We use BERT.", 2020), (2, "Cited one", None, 2019),
          (3, "Cited two", None, 2018), (4, "Citer", None, 2021), (5, "Far away", None, None),
          (6, "Island", None, None)]
CITATIONS = [(1, 2), (2, 3), (4, 1), (5, 3)]           # 6 has no links at all
CLEAR = ["runs", "qrels", "queries", "concept_aliases", "paper_concepts", "concepts",
         "paper_authors", "authors", "emb_bge_base", "citations", "papers", "venues"]


@pytest.fixture(scope="module")
def conn():
    from citehop.apply_sql import statements
    from citehop.db import configure, connect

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
        cur.execute("UPDATE papers SET venue_id = NULL")
        for table in CLEAR:
            cur.execute("DELETE FROM " + table)
        cur.execute("INSERT INTO venues (venue_id, name) VALUES (1, 'ACL')")
        cur.executemany("INSERT INTO papers (corpusid, title, abstract, year) VALUES (?, ?, ?, ?)",
                        PAPERS)
        cur.executemany("INSERT INTO citations VALUES (?, ?)", CITATIONS)
        cur.execute("UPDATE papers p SET n_cited_by = "
                    "(SELECT COUNT(*) FROM citations c WHERE c.cited_id = p.corpusid)")
        cur.execute("UPDATE papers SET venue_id = 1 WHERE corpusid IN (1, 5)")
        cur.executemany("INSERT INTO authors VALUES (?, ?)", [(7, "Ada"), (8, "Bob")])
        cur.executemany("INSERT INTO paper_authors VALUES (?, ?, ?)",
                        [(1, 7, 1), (1, 8, 2), (6, 8, 1)])
        emb = np.zeros(768, dtype="<f4")
        emb[0] = 1
        cur.execute("INSERT INTO concepts VALUES (9, 'BERT', 'method', 1, ?)", (emb.tobytes(),))
        cur.execute("INSERT INTO paper_concepts VALUES (1, 9, 'uses', 'BERT', 1)")
        connection.commit()
        yield connection
        cur.execute("UPDATE papers SET venue_id = NULL")
        for table in CLEAR:
            cur.execute("DELETE FROM " + table)
        connection.commit()


def kg_links(conn):
    cur = conn.cursor()
    cur.execute("SELECT a, b, rel FROM kg_links")
    rows = {tuple(r) for r in cur.fetchall()}
    cur.close()
    return rows


def test_neighbors_are_exactly_kg_links_rows(conn):
    links = kg_links(conn)
    for node in ("paper:1", "paper:2", "author:8", "concept:9", "venue:1", "paper:6"):
        got = set(papers.neighbors(conn, [node]))
        assert got == {row for row in links if row[0] == node}, node


def test_subgraph_one_hop_has_every_kind(conn):
    g = papers.subgraph(conn, "paper:1", hops=1)
    kinds = {n["id"]: n["kind"] for n in g["nodes"]}
    assert kinds == {"paper:1": "paper", "paper:2": "paper", "paper:4": "paper",
                     "author:7": "author", "author:8": "author", "concept:9": "concept",
                     "venue:1": "venue"}
    assert not g["truncated"] and "JSON_TABLE" in g["sql"]
    rels = {(e["source"], e["target"], e["rel"]) for e in g["edges"]}
    assert ("paper:1", "paper:2", "cites") in rels and ("paper:1", "concept:9", "uses") in rels
    assert len(rels) == 6                       # one edge per pair, not cites plus cited_by
    assert next(n for n in g["nodes"] if n["id"] == "concept:9")["detail"] == "method"


def test_subgraph_two_hops_and_caps(conn):
    two = papers.subgraph(conn, "paper:1", hops=2)
    ids = {n["id"] for n in two["nodes"]}
    assert {"paper:3", "paper:5", "paper:6"} <= ids        # via 2, via venue, via author 8
    capped = papers.subgraph(conn, "paper:1", hops=2, max_nodes=3)
    assert len(capped["nodes"]) == 3 and capped["truncated"]
    narrow = papers.subgraph(conn, "paper:1", hops=1, per_node=1)
    assert len(narrow["nodes"]) == 2
    with pytest.raises(LookupError):
        papers.subgraph(conn, "paper:99")
    for bad in ({"hops": 3}, {"max_nodes": 1}, {"per_node": 0}):
        with pytest.raises(ValueError):
            papers.subgraph(conn, "paper:1", **bad)
    with pytest.raises(ValueError):
        papers.subgraph(conn, "paper:1 OR 1=1")


def test_path_finds_shortest_and_respects_depth(conn):
    p = papers.path(conn, "paper:4", "paper:3")
    assert [n["id"] for n in p["nodes"]] == ["paper:4", "paper:1", "paper:2", "paper:3"]
    assert [e["rel"] for e in p["edges"]] == ["cites", "cites", "cites"]
    assert papers.path(conn, "paper:4", "paper:3", max_depth=2) is None
    q = papers.path(conn, "paper:1", "paper:6")
    assert [n["id"] for n in q["nodes"]] == ["paper:1", "author:8", "paper:6"]
    with pytest.raises(LookupError):
        papers.path(conn, "paper:1", "paper:99")


def test_citation_paths_one_and_two_hops(conn):
    out = papers.citation_paths(conn, [1], [2, 3, 4, 6, 1])
    assert out[2] == [{"source": 1, "target": 2, "rel": "cites"}]
    assert out[4] == [{"source": 1, "target": 4, "rel": "cited_by"}]
    assert out[3] == [{"source": 1, "target": 2, "rel": "cites"},
                      {"source": 2, "target": 3, "rel": "cites"}]
    assert 6 not in out and 1 not in out


def test_paper_detail_and_list(conn):
    d = papers.paper_detail(conn, 1)
    assert d["venue"] == "ACL" and [a["name"] for a in d["authors"]] == ["Ada", "Bob"]
    assert d["concepts"][0]["evidence"] in d["abstract"]
    assert [r["corpusid"] for r in d["references"]] == [2] and d["n_references"] == 1
    assert [r["corpusid"] for r in d["cited_by"]] == [4]
    assert papers.paper_detail(conn, 99) is None
    page = papers.list_papers(conn, title="cited", page=1, page_size=1)
    assert page["total"] == 2 and len(page["items"]) == 1
    assert papers.list_papers(conn, title="100%_")["total"] == 0  # LIKE wildcards escaped


def test_answer_sources_and_dev_questions(conn):
    rows, missing = papers.answer_sources(conn, [2, 1, 99, 1])
    assert [r["chunk_id"] for r in rows] == ["paper:2", "paper:1"] and missing == [99]
    assert rows[1]["passage"] == "We use BERT." and rows[0]["passage"] == "Cited one"
    cur = conn.cursor()
    cur.executemany("INSERT INTO queries VALUES (?, ?, ?, 'inline', ?)",
                    [(1, "dev broad", "broad", "dev"), (2, "dev specific", "specific", "dev"),
                     (3, "test q", "specific", "test")])
    conn.commit()
    try:
        assert [q["id"] for q in papers.sample_questions(conn, "dev")] == [2, 1]
        with pytest.raises(ValueError):
            papers.sample_questions(conn, "train")
    finally:
        cur.execute("DELETE FROM queries")
        conn.commit()


def test_search_log_row_holds_the_keyed_hash(conn):
    from citehop import observability

    cur = conn.cursor()
    cur.execute("DELETE FROM search_log")
    assert observability.log_search(conn, "Some Query", "E", 3, 41.6, key="k")
    cur.execute("SELECT query_hash, config, n_results, latency_ms FROM search_log")
    row = cur.fetchone()
    assert bytes(row[0]) == observability.query_hash("some query", "k")
    assert tuple(row[1:]) == ("E", 3, 42)
    cur.execute("DELETE FROM search_log")
    conn.commit()


def test_corpus_stats_counts_the_litsearch_tables(conn):
    stats = papers.corpus_stats(conn, "9573fb284a1026c998df47024b888a163f0f0e25")
    assert stats["corpus_version"] == "litsearch:9573fb284a10"
    assert (stats["papers"], stats["papers_with_abstract"], stats["citations"]) == (6, 1, 4)
    assert (stats["authors"], stats["venues"], stats["concepts"]) == (2, 1, 1)
