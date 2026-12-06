# CiteHop HTTP API

FastAPI app: `citehop/api/main.py` (routes) and `citehop/api/schemas.py` (Pydantic models). The
OpenAPI document is the contract: `http://127.0.0.1:8000/docs`, or `frontend/lib/api/openapi.json`
in the repository. Routes are thin: SQL lives in `sql/search/` and `sql/graph/`, called from
`citehop/paper_search.py` and `citehop/papers.py`. Unknown request fields are rejected.

| Route | Notes |
|---|---|
| `GET /api/v1/health` | Always 200 while the API runs; `services.mariadb` is `ready` or `unavailable`. |
| `POST /api/v1/papers/search` | `query` (1 to 1,000 characters), `config` (`A` to `N`, `R`, or `P`; default `N`), `k` 1 to 100 (default 10). Each hit: `corpusid`, `rank`, `score` (config-specific), `found_via` (`kw`, `vec`, `cite`, `concept`, `author`), `title`, `abstract`, `year`, `n_cited_by`, `source_url`, and `path`: for a citation hit, the 1 or 2 hop citation link to another keyword or meaning hit. Configs A and M never load the model. Config R also loads the reranker (`CITEHOP_RERANK_DEVICE`: `cpu`, `mps` or `cuda`; unset picks the best one; `CITEHOP_WARM_RERANKER=1` loads it at startup). Writes one `search_log` row (keyed hash only). |
| `POST /api/v1/papers/answer` | Optional and ungraded. `question` and 1 to 5 `corpusids` from a search. The server reads the abstracts; clients cannot send text. Returns the answer, citations (`S1`...) and the cited abstracts. |
| `GET /api/v1/papers` | `title` (substring, `%` and `_` are literal), `page`, `page_size` up to 100. Most cited first. |
| `GET /api/v1/paper/{corpusid}` | Title, abstract, year, venue, authors in byline order, concepts with their exact quote, the 10 most cited references and citing papers, counts. |
| `GET /api/v1/graph/{node}` | `node` is `paper:<id>`, `author:<id>`, `concept:<id>` or `venue:<id>`. `hops` 1 or 2, `max_nodes` 2 to 200 (default 60), `per_node` 1 to 50 (default 12). Returns `nodes` (with `kind`, `label`, `detail`, `weight`, `depth`), `edges` (`kg_links` rows), `truncated`, and `sql`: the one-hop query it ran. |
| `GET /api/v1/graph/{node}/path` | `target` node, `max_depth` 1 to 4. `found: false` when there is no path within the limit. |
| `GET /api/v1/questions` | `limit` 1 to 20. LitSearch dev questions for the Search page; the test split is never served. |
| `GET /api/v1/stats` | Live counts: papers, abstracts, vectors, citations, authors, venues, concepts, quoted links, dev and test questions, and the LitSearch revision. |
| `GET /api/v1/results/test` | The one M7 test run from `results/main_table.csv`: four metrics per config, the difference to C with its 95 % bootstrap interval, frozen weights, p50 and p95. 404 `no_test_results` if no finished run is saved. Never reads the test questions. |
| `GET /api/v1/runs`, `/runs/{id}`, `/runs/{id}/export` | Saved prototype evaluation runs (history, `results/runs/`). See [history/EVALUATION.md](history/EVALUATION.md). |

## Errors

Request-schema violations return FastAPI's 422 `detail` list. Every other error returns
`{"error", "message"}`. Messages are fixed strings; exception text, hosts, credentials and file
paths are only logged.

| HTTP | `error` | Meaning |
|---|---|---|
| 404 | `not_found`, `unknown_papers`, `run_not_found` | No such paper or node, a paper id sent to `/papers/answer` is unknown, or no such run. |
| 422 | `invalid_request` | Semantically invalid input. |
| 429 | `generation_busy` | One answer is already being generated. Not queued or retried. |
| 500 | `malformed_run`, `reranker_failed`, `internal_error` | Unreadable saved run, the config R model returned unusable scores, or an unexpected server error. |
| 503 | `mariadb_unavailable`, `embedder_unavailable`, `reranker_unavailable` | Database down, the ml extra is missing, or the config R model is not installed. |
| 504 | `query_timeout` | A query ran longer than `API_STATEMENT_SECONDS`. |

`/papers/answer` returns 200 for every generation outcome. Check `status`: `answered`,
`insufficient_evidence`, `invalid_citations` or `provider_error`. With `provider_error` the sources
are still returned and `reason` is a fixed message.

## Concurrency and limits

Handlers are synchronous `def`s, so FastAPI runs the blocking MariaDB, embedding and Ollama
calls in its thread pool. Query embedding is serialized per process by a lock. One generation
runs per process; a concurrent request gets an immediate 429. Connections come from a pool
(`API_DB_POOL_SIZE`) signed in as the read-only `citehop_api` user, and every statement is
limited to `API_STATEMENT_SECONDS`. `CITEHOP_EMBEDDER=fake` swaps in a deterministic hash
embedder for CI and load tests.

## Frontend client

`frontend/lib/api/client.ts` is the only client. It wraps
[openapi-fetch](https://openapi-ts.dev/openapi-fetch/) with types that
[openapi-typescript](https://openapi-ts.dev/) generates from `openapi.json` into `schema.d.ts`.
In the browser it calls the same-origin `/api/*` Next proxy; in server code it calls
`API_UPSTREAM`. After any schema change, run `make api-types`; `tests/test_api.py` fails while
`openapi.json` is out of date.

## Smoke check

```bash
make api                               # terminal 1
make frontend                          # terminal 2
.venv/bin/python scripts/smoke_api.py  # via the Next proxy on :3000; no generator call
```
