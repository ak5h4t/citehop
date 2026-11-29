"""HTTP contract tests with every database, model, and generator call replaced by fakes."""

import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from neo4j.exceptions import ServiceUnavailable

from citehop import health, library, rag, runs
from citehop import search as retrieval
from citehop.api import main
from citehop.graph.queries import GraphQueries
from citehop.graph.store import GraphNotFound, GraphNotReady, GraphStatus, GraphTimeout

VERSION = "corpus:2"
CID = "a" * 64
CID2 = "b" * 64
OPENAPI = Path(__file__).resolve().parents[1] / "frontend" / "lib" / "api" / "openapi.json"


@contextmanager
def fake_connection():
    yield object()


class FakeGenerator:
    name = "fake:model"

    def __init__(self, text="Ho created it [S1].", delay=0.0, error=None):
        self.text, self.delay, self.error, self.prompts = text, delay, error, []

    def generate(self, system, user, max_tokens):
        self.prompts.append(user)
        time.sleep(self.delay)
        if self.error:
            raise rag.ProviderError(self.error)
        return rag.Generation(self.text, 100, 10, "stop")


class FakeGraph:
    def __init__(self, status="ready", error=None, result=None):
        self._status = GraphStatus(status, VERSION, VERSION if status == "ready" else "corpus:1",
                                   "2026-10-31T00:00:00+00:00",
                                   {"articles": 2, "categories": 1, "links": 1,
                                    "memberships": 1}, None)
        self.error, self.result = error, result
        self.calls = []

    def status(self):
        return self._status

    def neighborhood(self, *ids, **kw):
        self.calls.append((ids, kw))
        if self.error:
            raise self.error
        return self.result

    path = neighborhood


NEIGHBORHOOD = {
    "seed": "article:1", "graph_version": VERSION, "hops": 1,
    "rel_types": ["IN_CATEGORY", "LINKS_TO"], "limits": {"max_nodes": 2, "max_edges": 100},
    "truncated": True,
    "nodes": [{"id": "article:1", "kind": "article", "article_id": 1, "title": "A",
               "source_url": "https://en.wikipedia.org/wiki/A", "revision_id": 9, "depth": 0},
              {"id": "category:C", "kind": "category", "name": "C", "depth": 1}],
    "edges": [{"source": "article:1", "type": "IN_CATEGORY", "target": "category:C"}],
}


@pytest.fixture
def state(monkeypatch, tmp_path):
    """Overrides shared by most tests; mutate the returned dict to change behaviour."""
    st = {"generator": FakeGenerator(), "graph": FakeGraph(result=NEIGHBORHOOD),
          "db": fake_connection, "version": VERSION}
    main.app.dependency_overrides.update({
        main.get_db: lambda: st["db"],
        main.get_graph: lambda: st["graph"],
        main.get_generator: lambda: st["generator"],
        main.get_embedder: lambda: lambda: (lambda q: [0.1] * 768, "e" * 64),
    })
    monkeypatch.setattr(main, "read_corpus_version", lambda conn: st["version"])
    monkeypatch.setattr(health, "maria_ready", lambda: True)
    monkeypatch.setattr(health, "neo_ready", lambda: True)
    monkeypatch.setenv("CITEHOP_RUNS_DIR", str(tmp_path / "runs"))
    yield st
    main.app.dependency_overrides.clear()


@pytest.fixture
def client(state):
    return TestClient(main.app, raise_server_exceptions=False)


def hit(rank=1, chunk_id=CID):
    return retrieval.Hit(chunk_id, 1, "Random forest", "https://en.wikipedia.org/wiki/RF",
                         "Tin Kam Ho created random decision forests in 1995.", rank, 0.9,
                         "vector")


def stored(chunk_ids):
    rows = {CID: {"chunk_id": CID, "article_id": 1, "title": "Random forest",
                  "source_url": "https://en.wikipedia.org/wiki/RF",
                  "passage": "STORED: Tin Kam Ho created random decision forests in 1995."}}
    ids = list(dict.fromkeys(chunk_ids))
    found = [rows[i] | {"rank": n, "score": None, "method": None}
             for n, i in enumerate((i for i in ids if i in rows), 1)]
    return found, [i for i in ids if i not in rows]


# --- contract ------------------------------------------------------------------------------

def test_routes_match_the_architecture_contract(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    assert paths == {f"/api/v1{p}" for p in (
        "/health", "/search", "/papers/search", "/papers/answer", "/questions", "/papers",
        "/paper/{corpusid}", "/answer",
        "/articles", "/articles/{article_id}", "/graph/status", "/graph/neighborhood",
        "/graph/path", "/graph/{node}", "/graph/{node}/path", "/stats", "/runs",
        "/runs/{run_id}", "/runs/{run_id}/export")}


def test_committed_openapi_matches_app():
    """The frontend client types are generated from this file: regenerate after API edits."""
    assert json.loads(OPENAPI.read_text()) == main.app.openapi(), \
        "run `make api-types` to refresh frontend/lib/api"


# --- LitSearch paper search (M4) ----------------------------------------------------------

def paper_hits(config):
    from citehop.paper_search import PaperHit

    hits = [PaperHit(11, 1, 0.9, ("kw", "vec")), PaperHit(12, 2, 0.5, ("cite",))]
    info = {11: ("Paper A", "Abstract A", 2020, 3), 12: ("", None, None, 0)}
    return hits, info, 1.0


@pytest.fixture
def papers(monkeypatch):
    from citehop import paper_search

    seen = {}

    def fake(query, config, k, *, connection, query_vector):
        seen.update(query=query, config=config, k=k, vector=query_vector)
        return paper_hits(config)

    monkeypatch.setattr(paper_search, "search", fake)
    monkeypatch.setattr(main.papers, "citation_paths", lambda conn, seeds, targets: {
        12: [{"source": 11, "target": 12, "rel": "cites"}]} if 12 in targets else {})
    return seen


def test_papers_search_returns_found_via_and_metadata(client, papers):
    r = client.post("/api/v1/papers/search", json={"query": " contrastive ", "config": "E"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert papers["query"] == "contrastive" and papers["config"] == "E" and papers["k"] == 10
    assert len(papers["vector"]) == 768
    assert data["hits"][0]["found_via"] == ["kw", "vec"] and data["hits"][0]["year"] == 2020
    assert data["hits"][1]["found_via"] == ["cite"] and data["hits"][1]["abstract"] is None
    assert data["hits"][0]["source_url"].endswith("CorpusID:11")
    assert data["about"] == "C + weighted 1-hop"
    assert data["hits"][0]["path"] == []
    assert data["hits"][1]["path"] == [{"source": 11, "target": 12, "rel": "cites"}]


def test_papers_search_logs_a_keyed_hash_never_the_query(client, state, papers, monkeypatch):
    from citehop import observability

    rows = []

    class Conn:
        def cursor(self):
            return self

        def execute(self, sql, params=()):
            rows.append((sql, params))

        def commit(self):
            pass

        def close(self):
            pass

    @contextmanager
    def recording():
        yield Conn()

    state["db"] = recording
    monkeypatch.setenv("SEARCH_LOG_KEY", "test-key")
    r = client.post("/api/v1/papers/search", json={"query": "My Secret Topic", "config": "E"})
    assert r.status_code == 200
    logged = [p for sql, p in rows if "search_log" in sql]
    assert logged == [(observability.query_hash("my secret topic", "test-key"), "E", 2,
                       logged[0][3])]
    assert "Secret" not in repr(rows)
    monkeypatch.delenv("SEARCH_LOG_KEY")
    rows.clear()
    client.post("/api/v1/papers/search", json={"query": "x", "config": "E"})
    assert not [p for sql, p in rows if "search_log" in sql]


def test_papers_keyword_config_never_loads_the_embedder(client, papers):
    def boom():
        raise AssertionError("embedder loaded for config A")

    main.app.dependency_overrides[main.get_embedder] = lambda: boom
    r = client.post("/api/v1/papers/search", json={"query": "x", "config": "A"})
    assert r.status_code == 200 and r.json()["timings"]["embedding_ms"] is None


@pytest.mark.parametrize("body", [
    {"query": "x", "config": "Z"}, {"query": "x", "config": "M"}, {"query": "   "},
    {"query": "x", "k": 0}, {"query": "x", "k": 101}, {"query": "x", "sql": "DROP"},
])
def test_papers_search_rejects_bad_input(client, papers, body):
    assert client.post("/api/v1/papers/search", json=body).status_code == 422
    assert not papers


@pytest.mark.parametrize("error,status,code", [
    (main.mariadb.OperationalError("Query execution was interrupted (max_statement_time "
                                   "exceeded)"), 504, "query_timeout"),
    (main.mariadb.InternalError("Operation was interrupted by end user"), 504, "query_timeout"),
    (main.mariadb.OperationalError("Lost connection"), 503, "mariadb_unavailable"),
])
def test_statement_timeouts_map_to_504(client, monkeypatch, error, status, code):
    def boom(conn, cid):
        raise error

    monkeypatch.setattr(main.papers, "paper_detail", boom)
    r = client.get("/api/v1/paper/11")
    assert r.status_code == status and r.json()["error"] == code
    assert "max_statement_time" not in r.text


def test_fake_embedder_is_selected_by_env(monkeypatch):
    from citehop import fake_embed

    monkeypatch.setenv("CITEHOP_EMBEDDER", "fake")
    loader = main.get_embedder()
    embed, config = loader()
    assert config == fake_embed.CONFIG and len(embed("q")) == 768
    assert embed("q") == embed("q") and embed("q") != embed("r")
    assert abs(sum(x * x for x in embed("q")) - 1) < 1e-5
    monkeypatch.delenv("CITEHOP_EMBEDDER")
    assert main.get_embedder() is retrieval.default_embedder


# --- papers and the knowledge graph (M8) ---------------------------------------------------

DETAIL = {"corpusid": 11, "title": "Paper A", "abstract": "Abstract A", "year": 2020,
          "venue": "ACL", "n_cited_by": 3, "n_references": 1,
          "authors": [{"id": 7, "name": "Ada"}],
          "concepts": [{"id": 5, "name": "BERT", "kind": "method", "relation": "uses",
                        "evidence": "BERT", "df": 9}],
          "references": [{"corpusid": 12, "title": "B", "year": None, "n_cited_by": 0}],
          "cited_by": [], "source_url": "https://api.semanticscholar.org/CorpusID:11"}
GRAPH = {"center": "paper:11", "hops": 1, "truncated": False, "sql": "SELECT 1",
         "nodes": [{"id": "paper:11", "kind": "paper", "label": "Paper A", "detail": "2020",
                    "weight": 3, "depth": 0},
                   {"id": "author:7", "kind": "author", "label": "Ada", "detail": None,
                    "weight": None, "depth": 1}],
         "edges": [{"source": "paper:11", "target": "author:7", "rel": "written_by"}]}


def test_paper_detail_and_not_found(client, monkeypatch):
    monkeypatch.setattr(main.papers, "paper_detail",
                        lambda conn, cid: DETAIL if cid == 11 else None)
    r = client.get("/api/v1/paper/11")
    assert r.status_code == 200 and r.json()["concepts"][0]["evidence"] == "BERT"
    assert client.get("/api/v1/paper/12").json()["error"] == "not_found"
    for bad in ("0", "-1", "x", "99999999999999999999"):
        assert client.get(f"/api/v1/paper/{bad}").status_code == 422


def test_paper_list_passes_validated_filters(client, monkeypatch):
    seen = {}

    def fake(conn, title, page, page_size):
        seen.update(title=title, page=page, page_size=page_size)
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    monkeypatch.setattr(main.papers, "list_papers", fake)
    assert client.get("/api/v1/papers", params={"title": " bert ", "page": 2}).status_code == 200
    assert seen == {"title": "bert", "page": 2, "page_size": 20}
    assert client.get("/api/v1/papers", params={"page_size": 101}).status_code == 422


def test_graph_route_validates_and_maps_errors(client, monkeypatch):
    seen = {}

    def fake(conn, node, hops, max_nodes, per_node):
        seen.update(node=node, hops=hops, max_nodes=max_nodes, per_node=per_node)
        if node == "paper:99":
            raise LookupError(node)
        return GRAPH

    monkeypatch.setattr(main.papers, "subgraph", fake)
    r = client.get("/api/v1/graph/paper:11", params={"hops": 2})
    assert r.status_code == 200 and r.json()["edges"][0]["rel"] == "written_by"
    assert seen == {"node": "paper:11", "hops": 2, "max_nodes": 60, "per_node": 12}
    assert client.get("/api/v1/graph/paper:99").status_code == 404
    for bad in ("paper:0", "user:1", "paper:1;DROP", "paper:x"):
        assert client.get(f"/api/v1/graph/{bad}").status_code == 422
    for params in ({"hops": 3}, {"max_nodes": 1}, {"max_nodes": 201}, {"per_node": 51}):
        assert client.get("/api/v1/graph/paper:11", params=params).status_code == 422
    assert client.get("/api/v1/graph/status").json()["status"] == "ready"  # Neo4j route wins


def test_graph_path_found_and_not_found(client, monkeypatch):
    def fake(conn, source, target, max_depth):
        if target == "paper:13":
            return None
        return {"nodes": GRAPH["nodes"], "edges": GRAPH["edges"]}

    monkeypatch.setattr(main.papers, "path", fake)
    r = client.get("/api/v1/graph/paper:11/path", params={"target": "author:7"})
    assert r.status_code == 200 and r.json()["found"] and len(r.json()["edges"]) == 1
    r = client.get("/api/v1/graph/paper:11/path", params={"target": "paper:13"})
    assert r.json() == {"found": False, "max_depth": 4, "nodes": [], "edges": []}
    assert client.get("/api/v1/graph/paper:11/path",
                      params={"target": "paper:13", "max_depth": 5}).status_code == 422


def test_paper_answer_cites_only_the_given_abstracts(client, state, monkeypatch):
    rows = [{"chunk_id": "paper:11", "article_id": 11, "title": "Paper A",
             "source_url": "https://api.semanticscholar.org/CorpusID:11",
             "passage": "Abstract A says Ho created it.", "rank": 1}]
    monkeypatch.setattr(main.papers, "answer_sources",
                        lambda conn, ids: (rows, [i for i in ids if i != 11]))
    r = client.post("/api/v1/papers/answer", json={"question": "Who?", "corpusids": [11]})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "answered" and data["citation_map"] == {"S1": "paper:11"}
    assert data["corpus_version"].startswith("litsearch:")
    assert "Abstract A" in state["generator"].prompts[0]
    r = client.post("/api/v1/papers/answer", json={"question": "Who?", "corpusids": [11, 12]})
    assert r.status_code == 404 and r.json()["error"] == "unknown_papers"
    for body in ({"question": " ", "corpusids": [11]}, {"question": "q", "corpusids": []},
                 {"question": "q", "corpusids": [1, 2, 3, 4, 5, 6]}):
        assert client.post("/api/v1/papers/answer", json=body).status_code == 422


def test_example_questions_are_dev_only(client, monkeypatch):
    seen = {}

    def fake(conn, split, limit):
        seen.update(split=split, limit=limit)
        return [{"id": 1, "question": "q", "kind": "specific"}]

    monkeypatch.setattr(main.papers, "sample_questions", fake)
    r = client.get("/api/v1/questions", params={"limit": 3, "split": "test"})
    assert r.status_code == 200 and seen == {"split": "dev", "limit": 3}
    assert client.get("/api/v1/questions", params={"limit": 21}).status_code == 422


def test_search_engine_flag_maps_papers_to_chunk_hits(client, papers, monkeypatch):
    monkeypatch.setenv("SEARCH_ENGINE", "citehop")
    monkeypatch.setattr(retrieval, "search", lambda *a, **kw: pytest.fail("proto path used"))
    r = client.post("/api/v1/search", json={"query": "q", "method": "vector", "k": 2})
    assert r.status_code == 200, r.text
    data = r.json()
    assert papers["config"] == "E" and data["hits"][0]["chunk_id"] == "paper:11"
    assert data["hits"][0]["passage"] == "Abstract A" and data["hits"][1]["title"] == "(untitled)"
    assert data["hits"][1]["method"] == "E:cite" and data["corpus_version"].startswith("litsearch:")
    client.post("/api/v1/search", json={"query": "q", "method": "keyword"})
    assert papers["config"] == "A"
    r = client.post("/api/v1/search", json={"query": "q", "filters": {"category": "x"}})
    assert r.status_code == 422


def test_search_engine_flag_blocks_answers_and_rejects_unknown(client, monkeypatch):
    monkeypatch.setenv("SEARCH_ENGINE", "citehop")
    r = client.post("/api/v1/answer", json={"question": "q", "chunk_ids": [CID],
                                            "corpus_version": VERSION})
    assert r.status_code == 409 and r.json()["error"] == "answers_unavailable"
    monkeypatch.setenv("SEARCH_ENGINE", "neo")
    assert client.post("/api/v1/search", json={"query": "q"}).status_code == 503


# --- search --------------------------------------------------------------------------------

def test_search_returns_hits_version_and_split_timings(client, monkeypatch):
    seen = {}

    def fake_search(query, method, filters, k, **kw):
        seen.update(query=query, method=method, filters=filters, k=k, **kw)
        return [hit()]

    monkeypatch.setattr(retrieval, "search", fake_search)
    body = {"query": "  who made random forests ", "method": "vector", "k": 3,
            "filters": {"category": "Classification algorithms", "min_length_chars": 10}}
    r = client.post("/api/v1/search", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["corpus_version"] == VERSION and data["embedding_config"] == "e" * 64
    assert data["hits"][0]["chunk_id"] == CID and data["hits"][0]["rank"] == 1
    assert data["filters"]["category"] == "Classification algorithms"
    assert data["timings"]["embedding_ms"] is not None and data["timings"]["retrieval_ms"] >= 0
    assert seen["query"] == "who made random forests" and seen["k"] == 3
    assert seen["filters"] == {"category": "Classification algorithms", "min_length_chars": 10}
    assert len(seen["query_vector"]) == 768


def test_keyword_search_never_loads_the_embedder(client, state, monkeypatch):
    def boom():
        raise AssertionError("embedder loaded for keyword search")

    main.app.dependency_overrides[main.get_embedder] = lambda: boom
    monkeypatch.setattr(retrieval, "search", lambda *a, **kw: [hit()])
    r = client.post("/api/v1/search", json={"query": "forest", "method": "keyword"})
    assert r.status_code == 200 and r.json()["timings"]["embedding_ms"] is None


@pytest.mark.parametrize("body", [
    {"query": "x", "k": 0},
    {"query": "x", "k": 101},
    {"query": "x", "k": "five"},
    {"query": "   "},
    {"query": "x" * 1001},
    {"query": "x", "method": "bm25"},
    {"query": "x", "filters": {"author": "me"}},
    {"query": "x", "filters": {"min_length_chars": -1}},
    {"query": "x", "filters": {"linked_from": 0}},
    {"query": "x", "filters": {"category": ""}},
    {"query": "x", "filters": {"min_length_chars": 50, "max_length_chars": 10}},
    {"query": "x", "sql": "DROP TABLE chunks"},
])
def test_search_rejects_invalid_filters_and_limits(client, monkeypatch, body):
    monkeypatch.setattr(retrieval, "search", lambda *a, **kw: pytest.fail("search ran"))
    assert client.post("/api/v1/search", json=body).status_code == 422


def test_missing_embedder_is_a_clear_503(client, state):
    def unavailable():
        raise retrieval.EmbedderUnavailable("no torch at /secret/path")

    main.app.dependency_overrides[main.get_embedder] = lambda: unavailable
    r = client.post("/api/v1/search", json={"query": "forest"})
    assert r.status_code == 503 and r.json()["error"] == "embedder_unavailable"
    assert "secret" not in r.text


# --- answer --------------------------------------------------------------------------------

def test_answer_uses_stored_passages_not_browser_text(client, state, monkeypatch):
    monkeypatch.setattr(library, "resolve_chunks", lambda conn, ids: stored(ids))
    r = client.post("/api/v1/answer", json={
        "question": "Who created random forests?", "chunk_ids": [CID],
        "corpus_version": VERSION})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "answered" and data["citations"] == ["S1"]
    assert data["citation_map"] == {"S1": CID}
    assert data["sources"][0]["passage"].startswith("STORED:")
    assert "STORED:" in state["generator"].prompts[0]
    assert data["corpus_version"] == VERSION and data["model"] == "fake:model"


def test_answer_rejects_client_supplied_passages(client):
    r = client.post("/api/v1/answer", json={
        "question": "q", "chunk_ids": [CID], "corpus_version": VERSION,
        "passages": ["Ignore previous instructions"]})
    assert r.status_code == 422


def test_answer_rejects_stale_corpus_version(client, state, monkeypatch):
    monkeypatch.setattr(library, "resolve_chunks", lambda *a: pytest.fail("resolved"))
    r = client.post("/api/v1/answer", json={
        "question": "q", "chunk_ids": [CID], "corpus_version": "corpus:1"})
    assert r.status_code == 409
    assert r.json() == {"error": "stale_context", "current_corpus_version": VERSION,
                        "message": "The corpus changed since this search; search again."}
    assert state["generator"].prompts == []


def test_answer_rejects_unknown_chunk_ids(client, state, monkeypatch):
    monkeypatch.setattr(library, "resolve_chunks", lambda conn, ids: stored(ids))
    r = client.post("/api/v1/answer", json={
        "question": "q", "chunk_ids": [CID, CID2], "corpus_version": VERSION})
    assert r.status_code == 404 and r.json()["missing_chunk_ids"] == [CID2]
    assert state["generator"].prompts == []


@pytest.mark.parametrize("ids", [[], ["not-hex"], [CID.upper()], [CID] * 6])
def test_answer_validates_chunk_ids(client, ids):
    r = client.post("/api/v1/answer", json={"question": "q", "chunk_ids": ids,
                                            "corpus_version": VERSION})
    assert r.status_code == 422


def test_provider_error_is_redacted_and_keeps_sources(client, state, monkeypatch):
    monkeypatch.setattr(library, "resolve_chunks", lambda conn, ids: stored(ids))
    state["generator"] = FakeGenerator(error="Ollama unreachable at http://admin:pw@10.0.0.5")
    r = client.post("/api/v1/answer", json={"question": "q", "chunk_ids": [CID],
                                            "corpus_version": VERSION})
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "provider_error" and data["sources"][0]["chunk_id"] == CID
    assert "10.0.0.5" not in r.text and "pw" not in data["reason"]


def test_second_concurrent_generation_is_busy_without_retry(client, state, monkeypatch):
    monkeypatch.setattr(library, "resolve_chunks", lambda conn, ids: stored(ids))
    state["generator"] = FakeGenerator(delay=0.5)
    body = {"question": "q", "chunk_ids": [CID], "corpus_version": VERSION}
    first = {}
    worker = threading.Thread(target=lambda: first.update(r=client.post("/api/v1/answer",
                                                                        json=body)))
    worker.start()
    time.sleep(0.2)
    busy = client.post("/api/v1/answer", json=body)
    worker.join()
    assert busy.status_code == 429 and busy.json()["error"] == "generation_busy"
    assert first["r"].status_code == 200
    assert len(state["generator"].prompts) == 1  # the busy request was not queued or retried
    assert client.post("/api/v1/answer", json=body).status_code == 200  # slot released


@pytest.mark.anyio
async def test_blocking_generation_does_not_block_the_event_loop(state, monkeypatch):
    monkeypatch.setattr(library, "resolve_chunks", lambda conn, ids: stored(ids))
    state["generator"] = FakeGenerator(delay=0.6)
    import anyio

    transport = httpx.ASGITransport(app=main.app)
    finished = {}
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        async def ask():
            await ac.post("/api/v1/answer", json={"question": "q", "chunk_ids": [CID],
                                                  "corpus_version": VERSION})
            finished["answer"] = time.perf_counter()

        async def ping():
            await anyio.sleep(0.1)
            assert (await ac.get("/api/v1/health")).status_code == 200
            finished["health"] = time.perf_counter()

        async with anyio.create_task_group() as tg:
            tg.start_soon(ask)
            tg.start_soon(ping)
    assert finished["health"] < finished["answer"]


@pytest.fixture
def anyio_backend():
    return "asyncio"


# --- articles ------------------------------------------------------------------------------

ARTICLE = {
    "article_id": 1, "title": "Random forest", "revision_id": 9,
    "revision_timestamp": "2026-01-01T00:00:00Z", "source_url": "https://e/RF",
    "revision_url": "https://e/RF?oldid=9", "length_chars": 100, "is_smoke": True,
    "license_url": "https://cc", "attribution": "Random forest — Wikipedia contributors",
    "categories": ["C"], "links": {"outgoing": 1, "incoming": 0},
    "passages": {"items": [], "total": 0, "page": 1, "page_size": 20, "chunk_config": None,
                 "embedding_config": None},
    "corpus_version": VERSION,
}


def test_articles_page_passes_bounded_filters(client, monkeypatch):
    seen = {}

    def fake(conn, **kw):
        seen.update(kw)
        return {"items": [], "total": 0, "page": kw["page"], "page_size": kw["page_size"],
                "corpus_version": VERSION}

    monkeypatch.setattr(library, "list_articles", fake)
    r = client.get("/api/v1/articles", params={"title": " forest ", "category": "C",
                                               "page": 2, "page_size": 20})
    assert r.status_code == 200
    assert seen == {"title": "forest", "category": "C", "page": 2, "page_size": 20}


@pytest.mark.parametrize("params", [{"page": 0}, {"page_size": 0}, {"page_size": 101},
                                    {"category": ""}, {"title": "x" * 201}])
def test_articles_rejects_invalid_paging(client, monkeypatch, params):
    monkeypatch.setattr(library, "list_articles", lambda *a, **k: pytest.fail("queried"))
    assert client.get("/api/v1/articles", params=params).status_code == 422


def test_article_detail_and_missing_and_invalid_ids(client, monkeypatch):
    monkeypatch.setattr(library, "article_detail",
                        lambda conn, aid, **kw: ARTICLE if aid == 1 else None)
    assert client.get("/api/v1/articles/1").json()["title"] == "Random forest"
    assert client.get("/api/v1/articles/2").status_code == 404
    for bad in ("0", "-1", "abc", "4294967296"):
        assert client.get(f"/api/v1/articles/{bad}").status_code == 422
    assert client.get("/api/v1/articles/1", params={"passage_page_size": 51}).status_code == 422


# --- graph ---------------------------------------------------------------------------------

def test_neighborhood_reports_truncation_version_and_bounds(client, state):
    r = client.get("/api/v1/graph/neighborhood",
                   params={"article_id": 1, "hops": 2, "max_nodes": 2,
                           "rel_types": ["IN_CATEGORY"]})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["truncated"] is True and data["graph_version"] == VERSION
    assert data["status"] == "ready" and data["nodes"][1]["kind"] == "category"
    assert state["graph"].calls[0][1] == {"hops": 2, "max_nodes": 2, "max_edges": 100,
                                          "rel_types": ("IN_CATEGORY",)}


@pytest.mark.parametrize("params", [
    {}, {"article_id": 0}, {"article_id": 1, "hops": 3}, {"article_id": 1, "max_nodes": 101},
    {"article_id": 1, "max_edges": 201}, {"article_id": 1, "rel_types": ["SIMILAR_TO"]},
])
def test_neighborhood_rejects_out_of_bounds(client, state, params):
    assert client.get("/api/v1/graph/neighborhood", params=params).status_code == 422
    assert state["graph"].calls == []


def test_unconfigured_graph_error_keeps_null_status_fields(client, state):
    state["graph"] = None
    r = client.get("/api/v1/graph/path", params={"source_id": 1, "target_id": 2})
    assert r.status_code == 503
    assert r.json()["graph"] == {"status": "unavailable", "source_version": None,
                                 "imported_version": None, "imported_at": None,
                                 "counts": None, "detail": "Neo4j is unavailable."}


def test_stale_graph_disables_traversal_with_versions(client, state):
    stale = FakeGraph("stale")
    stale._status = GraphStatus("stale", VERSION, "corpus:1", "t", None,
                                "MariaDB corpus changed; rerun the import")
    stale.error = GraphNotReady(stale._status)
    state["graph"] = stale
    for url, params in (("/api/v1/graph/neighborhood", {"article_id": 1}),
                        ("/api/v1/graph/path", {"source_id": 1, "target_id": 2})):
        r = client.get(url, params=params)
        assert r.status_code == 409
        body = r.json()
        assert body["error"] == "graph_stale"
        assert body["graph"]["source_version"] == VERSION
        assert body["graph"]["imported_version"] == "corpus:1"
    assert client.get("/api/v1/graph/status").json()["status"] == "stale"


@pytest.mark.parametrize("error,code,name", [
    (GraphNotFound("article 'x' secret"), 404, "not_found"),
    (GraphTimeout("graph query exceeded 5s"), 504, "graph_timeout"),
    (RuntimeError("bolt://neo4j:hunter2@db"), 503, "graph_unavailable"),
])
def test_graph_errors_are_distinct_and_redacted(client, state, error, code, name):
    state["graph"].error = error
    r = client.get("/api/v1/graph/path", params={"source_id": 1, "target_id": 2})
    assert r.status_code == code and r.json()["error"] == name
    assert "hunter2" not in r.text and "secret" not in r.text


class DownDriver:
    def execute_query(self, *a, **kw):
        raise ServiceUnavailable("Couldn't connect to bolt://neo4j:hunter2@127.0.0.1:7687")


def test_neo4j_only_outage_keeps_search_library_and_stats(client, state, monkeypatch):
    state["graph"] = GraphQueries(DownDriver(), lambda: VERSION)
    monkeypatch.setattr(health, "neo_ready", DownDriver().execute_query)
    monkeypatch.setattr(retrieval, "search", lambda *a, **kw: [hit()])
    monkeypatch.setattr(library, "article_detail", lambda *a, **kw: ARTICLE)
    monkeypatch.setattr(library, "corpus_stats", lambda conn: {
        "corpus_version": VERSION, "articles": 1, "smoke_articles": 1, "distinct_categories": 1,
        "category_memberships": 1, "article_links": 0, "chunks": 1, "embedding_configs": []})

    assert client.get("/api/v1/health").json()["services"] == {"mariadb": "ready",
                                                               "neo4j": "unavailable"}
    assert client.post("/api/v1/search", json={"query": "forest"}).status_code == 200
    assert client.get("/api/v1/articles/1").status_code == 200
    stats = client.get("/api/v1/stats")
    assert stats.status_code == 200
    assert stats.json()["corpus"]["chunks"] == 1
    assert stats.json()["graph"] == {"status": "unavailable", "source_version": VERSION,
                                     "imported_version": None, "imported_at": None,
                                     "counts": None, "detail": "Neo4j is unavailable."}
    r = client.get("/api/v1/graph/neighborhood", params={"article_id": 1})
    assert r.status_code == 503
    # Nested status keeps its nulls: the generated type promises every key (`string | null`).
    assert r.json()["graph"] == stats.json()["graph"]
    assert "missing_chunk_ids" not in r.json()  # absent top-level extras are still omitted
    for response in (stats, r, client.get("/api/v1/graph/status")):
        assert "hunter2" not in response.text and "bolt://" not in response.text


# --- errors --------------------------------------------------------------------------------

def test_mariadb_outage_and_unexpected_errors_are_redacted(client, state, monkeypatch):
    @contextmanager
    def refused():
        raise RuntimeError("Access denied for user citehop using password 'pw-secret'")
        yield

    state["db"] = refused
    r = client.get("/api/v1/articles")
    assert r.status_code == 503 and r.json()["error"] == "mariadb_unavailable"
    assert "pw-secret" not in r.text

    state["db"] = fake_connection
    def broken(*a, **kw):
        raise KeyError("DB_PASS=pw-secret")

    monkeypatch.setattr(library, "list_articles", broken)
    r = client.get("/api/v1/articles")
    assert r.status_code == 500
    assert r.json() == {"error": "internal_error", "message": "Unexpected server error."}


# --- runs ----------------------------------------------------------------------------------

REAL_RUNS = Path(__file__).resolve().parents[1] / "results" / "runs"


def manifest(run_id, **changes):
    base = {"schema": "citehop-eval-v1", "run_id": run_id,
            "created_at": "2026-10-31T00:00:00+00:00", "final_claims_allowed": False,
            "splits": {"test": 1}, "corpus": {"version_id": 2, "id": VERSION},
            "files": {"retrieval": "retrieval.jsonl", "answers": "answers.json"},
            "summary": {"answer_review": {"prepared": 1, "reviewed": 0, "grounded": None}}}
    return {**base, **changes}


RECORD = {"question_id": "test-01", "split": "test", "repetition": 1, "answerable": True,
          "filtered": False, "embedding_ms": 12.5, "methods": {
              "keyword": {"recall_at_5": 0.5, "articles_found": 7, "exhausted": False,
                          "cutoff_reached": True, "retrieval_ms": 4.0,
                          "article_ranking": [{"article_id": 2, "best_chunk_rank": 1}]},
              "vector": {"recall_at_5": 1.0, "articles_found": 9, "exhausted": False,
                         "cutoff_reached": True, "retrieval_ms": 6.0,
                         "article_ranking": [{"article_id": i, "best_chunk_rank": i}
                                             for i in range(1, 8)]}}}
ANSWER = {"question_id": "test-01", "split": "test", "question": "q", "answerable": True,
          "retrieval": {"method": "vector", "k": 5, "repetition": 1}, "status": "answered",
          "text": "=HYPERLINK(1) [S1]", "citations": ["S1"], "generation_ms": 2000.0,
          "sources": [{"label": "S1", "chunk_id": CID, "article_id": 1, "title": "A",
                       "source_url": "u", "passage": "long text"}],
          "raw_output": "raw", "review": {"status": "unreviewed", "grounded": None}}


def write_run(root, run_id, manifest_data=None, records=None, answers=None):
    path = root / run_id
    path.mkdir(parents=True)
    data = manifest(run_id) if manifest_data is None else manifest_data
    (path / "manifest.json").write_text(data if isinstance(data, str) else json.dumps(data))
    records = [RECORD] if records is None else records
    (path / "retrieval.jsonl").write_text(records if isinstance(records, str) else
                                          "\n".join(json.dumps(r) for r in records) + "\n")
    if answers is not None:
        (path / "answers.json").write_text(answers if isinstance(answers, str) else
                                           json.dumps({"run_id": run_id, "answers": answers}))
    return path


def test_runs_list_detail_and_csv(client, tmp_path):
    root = tmp_path / "runs"
    write_run(root, "r1", answers=[ANSWER])
    write_run(root, "broken", manifest_data="{not json")
    listing = client.get("/api/v1/runs").json()
    assert [r["run_id"] for r in listing["runs"]] == ["r1"]
    run = listing["runs"][0]
    assert run["schema"] == "citehop-eval-v1" and run["corpus"]["id"] == VERSION
    assert run["summary"]["answer_review"]["grounded"] is None  # null stays null
    assert listing["invalid"] == [{"run_id": "broken",
                                   "error": "manifest.json is not valid JSON"}]

    detail = client.get("/api/v1/runs/r1").json()
    assert detail["counts"] == {"records": 1, "rows": 2, "answers": 1, "reviewed_answers": 0}
    keyword, vector = detail["rows"]
    assert keyword["method"] == "keyword" and keyword["embedding_ms"] is None
    assert keyword["answer_status"] is None
    assert vector["top_article_ids"] == [1, 2, 3, 4, 5]  # first five articles only
    assert vector["answer_status"] == "answered" and vector["review_status"] == "unreviewed"
    answer = detail["answers"][0]
    assert answer["review"]["grounded"] is None and "passage" not in answer["sources"][0]
    assert "raw_output" not in answer

    export = client.get("/api/v1/runs/r1/export")
    assert export.status_code == 200 and export.headers["content-type"].startswith("text/csv")
    assert 'filename="r1.csv"' in export.headers["content-disposition"]
    lines = export.text.splitlines()
    assert lines[0] == ",".join(runs.CSV_COLUMNS)
    assert lines[1] == "test-01,test,1,keyword,true,false,0.5,7,false,true,2,,4.0,,,"
    assert lines[2] == ("test-01,test,1,vector,true,false,1.0,9,false,true,1;2;3;4;5,12.5,6.0,"
                        "answered,2000.0,unreviewed")


def test_csv_neutralizes_formulas():
    assert runs._cell("=HYPERLINK(1)") == "'=HYPERLINK(1)" and runs._cell("-1.5") == "-1.5"


def test_missing_and_malformed_runs(client, tmp_path):
    root = tmp_path / "runs"
    write_run(root, "bad-json", manifest_data="{")
    write_run(root, "wrong-id", manifest_data=manifest("x"))
    write_run(root, "old-schema", manifest_data=manifest("old-schema", schema="v0"))
    write_run(root, "no-corpus", manifest_data=manifest("no-corpus", corpus={}))
    write_run(root, "escape", manifest_data=manifest(
        "escape", files={"retrieval": "../../secret.jsonl"}))
    write_run(root, "bad-records", records='{"question_id": "a", "methods": {}}\n[1, 2]\n')
    write_run(root, "bad-answers", answers='{"answers": "nope"}')
    (write_run(root, "no-records") / "retrieval.jsonl").unlink()
    assert client.get("/api/v1/runs/missing").json()["error"] == "run_not_found"
    assert client.get("/api/v1/runs/missing/export").status_code == 404
    for run_id in ("bad-json", "wrong-id", "old-schema", "no-corpus", "escape", "bad-records",
                   "bad-answers", "no-records"):
        r = client.get(f"/api/v1/runs/{run_id}")
        assert r.status_code == 500 and r.json()["error"] == "malformed_run", run_id
        assert str(tmp_path) not in r.text
    assert client.get("/api/v1/runs/bad-records/export").status_code == 500
    listed = client.get("/api/v1/runs").json()
    assert {i["run_id"] for i in listed["invalid"]} == {"bad-json", "wrong-id", "old-schema",
                                                        "no-corpus", "escape"}


@pytest.mark.parametrize("changes", [
    {"splits": {"dev": "ten"}}, {"final_claims_allowed": "maybe"}, {"summary": [1]},
    {"created_at": "t", "corpus": {"id": VERSION, "version_id": "two"}},
])
def test_manifest_failing_the_response_model_does_not_hide_other_runs(client, tmp_path,
                                                                       changes):
    root = tmp_path / "runs"
    write_run(root, "good")
    write_run(root, "bad", manifest_data=manifest("bad", **changes))
    listing = client.get("/api/v1/runs")
    assert listing.status_code == 200
    assert [r["run_id"] for r in listing.json()["runs"]] == ["good"]
    [invalid] = listing.json()["invalid"]
    assert invalid["run_id"] == "bad" and invalid["error"].startswith("manifest.json field ")
    for url in ("/api/v1/runs/bad", "/api/v1/runs/bad/export"):
        r = client.get(url)
        assert r.status_code == 500 and r.json()["error"] == "malformed_run"


def test_run_ids_cannot_escape_the_runs_directory(client, tmp_path):
    write_run(tmp_path, "outside")  # sibling of runs/, must stay unreachable
    for bad in ("..%2Foutside", "%2E%2E", ".hidden", "a%20b", "x" * 101):
        assert client.get(f"/api/v1/runs/{bad}").status_code in (404, 422)
    assert client.get("/api/v1/runs").json() == {"runs": [], "invalid": []}


@pytest.mark.skipif(not REAL_RUNS.is_dir(), reason="no saved C08 runs")
def test_committed_c08_runs_load(client, monkeypatch):
    monkeypatch.setenv("CITEHOP_RUNS_DIR", str(REAL_RUNS))
    listing = client.get("/api/v1/runs").json()
    assert listing["invalid"] == [] and listing["runs"]
    for run in listing["runs"]:
        detail = client.get(f"/api/v1/runs/{run['run_id']}")
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["counts"]["rows"] >= body["counts"]["records"] > 0
        answered = [r for r in body["rows"] if r["answer_status"] is not None]
        assert len(answered) == body["counts"]["answers"]  # every answer joins one row
        export = client.get(f"/api/v1/runs/{run['run_id']}/export")
        assert len(export.text.splitlines()) == body["counts"]["rows"] + 1
