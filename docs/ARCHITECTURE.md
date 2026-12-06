# Architecture

One MariaDB 11.8.9 database holds the papers, their text index, their vectors and the knowledge
graph. Python loads it and serves it; Next.js shows it. There is no second database and no
external vector store.

```text
            browser
               │ https
             Caddy ── /api/* ──► FastAPI (citehop/api) ──► MariaDB 11.8.9
               │                   │  pool, read-only user,      papers + FULLTEXT
               └── /* ──► Next.js  │  max_statement_time         emb_bge_base + vx_emb (HNSW, cosine)
                                   │                              citations, authors, venues,
                                   └─ BGE query embedder          concepts, kg_links view
                                      (in process, CPU)           runs, search_log
```

## Build once

| Step | Command | Code | Output |
|---|---|---|---|
| download LitSearch at a pinned revision | `make inspect` | `citehop/litsearch.py` | `data/raw/litsearch/` |
| papers, citations, `n_cited_by` | `make load-corpus` | `citehop/load_corpus.py` | 64,183 papers, 344,603 citations |
| questions, qrels, 20/80 split | `make load-questions` | `citehop/load_questions.py` | 119 dev, 478 test |
| one BGE vector per paper | `make embed-papers` | `citehop/embed_papers.py` | `data/vectors/bge_base/` |
| bulk load, then the vector index | `make load-vectors` | `citehop/load_vectors.py` | `emb_bge_base`, `vx_emb` |
| BM25 postings for keyword search | `make load-bm25` | `citehop/load_bm25.py`, `citehop/bm25.py` | `bm25_postings` (3.9 M rows), `bm25_meta` |
| authors, venues, concepts | M6 loaders | `citehop/enrich_s2.py`, concept extraction | `authors`, `venues`, `concepts`, `paper_concepts` |

Every loader can run twice without duplicates. Vector indexes are added after the bulk load,
never in a schema file.

## Every search

`POST /api/v1/papers/search` runs one configuration through `citehop/paper_search.py`:

| Step | SQL | Used by |
|---|---|---|
| keyword top 100, MariaDB full-text | `sql/search/keyword.sql` | A, C to L |
| keyword top 100, BM25 | `sql/search/bm25.sql` | M, N, R |
| meaning top 100: `ORDER BY VEC_DISTANCE_COSINE(emb, ?) LIMIT k` | `sql/search/vector.sql` | B to L |
| RRF fusion with `UNION ALL` and `GROUP BY` | `sql/search/fused.sql` | C to L |
| RRF of BM25 and meaning | `sql/search/fused_bm25.sql` | N, R |
| seeds, graph signals, rerank | `sql/search/citehop.sql` | D to L |
| cross-encoder over the top 30, blended with N's order by RRF | `sql/search/papers_text.sql`, `citehop/rerank.py` | R |

The question is embedded once in the API process (`citehop/embed.py`, pinned revision, BGE
query instruction) and bound as `<f4` bytes. Hits come back with `found_via`; citation hits also
get a 1 or 2 hop path to another hit (`sql/graph/citation_path.sql`). The app's default is N.
R is the only step outside SQL: a cross-encoder must read the question and the abstract together.

## The knowledge graph

`kg_links` (in `sql/kg_schema.sql`) is the graph: one row per edge between `paper:`, `author:`,
`concept:` and `venue:` nodes. Its ids are `CONCAT` strings, so it cannot use an index. The
Graph view therefore runs `sql/graph/neighbors.sql`, which returns exactly the `kg_links` rows
of a set of nodes but filters each branch on its own indexed column (0.1 s per hop instead of
0.9 s per node). See [TRAPS.md](TRAPS.md).

| Limit | Value | Where |
|---|---|---|
| hops per view | 1 or 2 | `citehop/papers.py` `MAX_HOPS` |
| edges per node | 1 to 50, default 12, most cited first | `sql/graph/neighbors.sql` |
| nodes per response | 2 to 200, default 60 | `MAX_NODES` |
| nodes in the browser view | 200 nodes, 400 edges | `frontend/lib/graph/model.ts` |
| path length | at most 4 links, 400 nodes per BFS level | `MAX_PATH_DEPTH`, `PATH_FRONTIER` |
| citation walk in search | 2 hops (`depth < LEAST(hops, 2)`) | `sql/search/citehop.sql` |

## HTTP API

FastAPI under `/api/v1` (details in [API.md](API.md)):

| Route | What |
|---|---|
| `GET /health` | API alive, MariaDB ready or not |
| `POST /papers/search` | one configuration, top k with `found_via` and citation paths |
| `POST /papers/answer` | optional, ungraded answer that cites only the given abstracts |
| `GET /papers`, `GET /paper/{id}` | list and one paper |
| `GET /graph/{node}`, `GET /graph/{node}/path` | subgraph and shortest path over `kg_links` |
| `GET /questions` | dev questions for the Search page (never test) |
| `GET /stats`, `GET /results/test`, `GET /runs...` | Dashboard counts, the test-split results table and saved prototype runs |

Handlers are plain `def`, so blocking MariaDB and model calls run in the thread pool. Errors
carry a fixed code and message, never exception text. A query stopped by
`max_statement_time` returns 504 `query_timeout`.

## Data access and logs

| Item | Setting |
|---|---|
| database user | `citehop_api`: SELECT, plus INSERT on `search_log` (`make db-api-user`) |
| connections | one pool per process, `API_DB_POOL_SIZE` (8) |
| statement limit | `API_STATEMENT_SECONDS` (5) per session and per user |
| query log | `search_log` stores HMAC-SHA256 of the normalized query under `SEARCH_LOG_KEY`, never the text |
| logs | JSON lines with `CITEHOP_LOG_FORMAT=json`: path, status, ms; never the query string |

## Evaluation

`citehop/evaluate_papers.py` writes every ranked list to `runs` and grades it twice: in Python
(`citehop/metrics.py`) and in SQL (`sql/grade.sql`). The two must agree. The split is a required
argument; the test split needs `--allow-test`. Results and manifests go to `results/litsearch/`.

## Production

`docker/prod/`: db, api (model baked in, non-root, read-only root FS), app (Next.js standalone)
and Caddy (HTTPS, security headers). Backups, the restore drill with golden queries, the load
budget, release, deploy and roll back are in [RUNBOOK.md](RUNBOOK.md); the checklist is
[SECURITY.md](SECURITY.md).

## Where the code lives

```text
citehop/              litsearch, load_*, embed, embed_papers, paper_search, papers, metrics,
                      evaluate_papers, db, db_users, observability, rag, runs
citehop/api/          FastAPI app and Pydantic models
sql/                  schema.sql, kg_schema.sql, grade.sql, search/*.sql, graph/*.sql
frontend/             Next.js: Search, Library, Graph, Dashboard
docker/               dev compose, my.cnf; prod/ stack
scripts/              checks, sweeps, backup, restore drill, load test, release, deploy
tests/                pytest: unit, db (CITEHOP_TEST_DB_NAME), model
```
