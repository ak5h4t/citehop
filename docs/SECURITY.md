# Security checklist (card #38)

Each line says what protects the item and how it is checked. "CI" means the GitHub Actions
workflow fails if the check fails.

## Data and secrets

| Item | How | Check |
|---|---|---|
| No secrets in git | `.env` is ignored; `.env.example` has placeholders only; `.dockerignore` keeps `.env` out of images | `git ls-files .env` is empty; gitleaks in the release script |
| No raw queries stored | `search_log` keeps HMAC-SHA256 under `SEARCH_LOG_KEY`, never the text; no key, no row | `tests/test_observability.py`, `tests/test_api.py::test_papers_search_logs_a_keyed_hash_never_the_query` |
| No query strings in logs | the access log writes method, path, status, ms | `citehop/observability.py`, `citehop/api/main.py::access_log` |
| Backups hold the same data as the database | stored under `backups/` (ignored by git), checked with SHA-256 | `scripts/restore_drill.sh` verifies `SHA256SUMS` |

## Database

| Item | How | Check |
|---|---|---|
| Least privilege for the API | `citehop_api`: SELECT on the database, INSERT on `search_log` only | `make db-api-user` prints the grants; DELETE and INSERT elsewhere were refused in M8 |
| No SQL injection | every value is bound; ids lists go through `JSON_TABLE`; identifiers that cannot be bound come only from names checked against a strict pattern | CI: `scripts/check_sql_safety.py`; `tests/test_papers_db.py` (bad node ids raise) |
| One query cannot hold the database | `max_statement_time` per session (`API_STATEMENT_SECONDS`, default 5) and per user | stopped queries return HTTP 504 `query_timeout` (`tests/test_api.py`) |
| Bounded graph walks | at most 2 hops, 50 edges per node, 200 nodes; paths at most 4 hops; every recursive CTE has a depth limit | `tests/test_papers_db.py`, `tests/test_paper_search_db.py` |
| Database not on the public network | in the prod stack only Caddy publishes ports; the db has no `ports:` | `docker/prod/docker-compose.yml` |

## API and web

| Item | How | Check |
|---|---|---|
| Validated inputs | Pydantic models with `extra="forbid"`, length and range limits; node ids by regex | `tests/test_api.py` (422 cases) |
| Safe errors | fixed codes and messages, never exception text, hosts or paths | `tests/test_api.py` |
| Bounded request bodies | Caddy `request_body max_size 64KB` | `docker/prod/Caddyfile` |
| HTTPS and headers | Caddy obtains certificates for `CITEHOP_DOMAIN`; HSTS, nosniff, frame deny, referrer and permissions policy; `Server` removed | `docker/prod/Caddyfile` |
| One generation at a time | a second answer request gets HTTP 429 at once | `tests/test_api.py` |
| Untrusted text in prompts | abstracts are escaped and fenced; the system prompt says to ignore instructions inside them | `tests/test_rag.py` |
| Test questions never served | `GET /questions` always reads the dev split | `tests/test_api.py::test_example_questions_are_dev_only` |

## Containers and supply chain

| Item | How | Check |
|---|---|---|
| Non-root | api runs as uid 10001, app as `node` | `docker/prod/*.Dockerfile` |
| Read-only root file system, no capabilities | `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges` for api and app | `docker/prod/docker-compose.yml` |
| Pinned images | `mariadb:11.8.9`, `python:3.11.14-slim-bookworm`, `node:26.12.1-bookworm-slim`, `caddy:2.10.2-alpine` | review |
| Pinned and hashed Python packages | `pip install --require-hashes`; torch comes from the PyTorch CPU index at an exact version | `docker/prod/api.Dockerfile` |
| Model pinned and offline | BGE at revision `a5beb1e3`, baked into the image; `HF_HUB_OFFLINE=1` | `docker/prod/api.Dockerfile` |
| Known vulnerable packages | `pip-audit` on `requirements.txt`, `npm audit --omit=dev --audit-level=high` | CI |
| GitHub Actions | `permissions: contents: read` | `.github/workflows/ci.yml` |

## Fixed advisories

| Date | Package | Advisories | Fix |
|---|---|---|---|
| 2026-12-06 | `filelock` 4.2.6 (through the Hugging Face libraries) | 15, among them GHSA-v72p-9mx4-gh3c | upgraded to 4.3.3 with `uv lock --upgrade-package filelock`; nothing else changed |

## Open items

- `pip-audit` ignores one advisory: PYSEC-2026-217 (CVE-2026-44172) in `mariadb==1.1.14`. It is SQL injection through `mysql_real_escape_string()` with the big5 character set over the text protocol in Connector/C. CiteHop never escapes values by hand: it binds them, and every table is utf8mb4. No fixed version of the Python package is listed. Recheck when one is; upgrading the pinned driver needs a human OK (rule 17).

- `npm audit` fails CI on high and above only; read moderate reports before each release.
- No rate limit beyond one generation at a time. Put one in Caddy or in front of it before a public launch.
- The `transformers` and `torch` code runs inside the API process; a model file is trusted at the pinned revision only.
