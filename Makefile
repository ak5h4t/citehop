COMPOSE = docker compose --env-file .env -f docker/docker-compose.yml
PY = .venv/bin/python
API_PORT ?= 8000
FRONTEND_PORT ?= 3000

.PHONY: help venv frontend-install db-up db-down db-restart db-reset db-shell check sql schema kg-schema inspect load-corpus load-questions embed-papers load-vectors check-vectors eval-papers scifact index-sweep enrich extract-concepts load-concepts tune freeze test-run main-table api frontend frontend-check e2e test test-db test-graph test-model graph-import graph-status api-types venv-ml embed-smoke embed embed-status rag-validate eval graph-retrieval-eval lint locks db-api-user prod-build prod-up prod-down prod-health prod-db-user backup restore-drill golden load-test security-check
help: ## list targets
	@grep -E '^[a-z-]+:.*##' Makefile | sed 's/:.*##/ -/'
venv: ## install locked Python runtime and dev dependencies (requires uv, Connector/C)
	uv sync --locked
venv-ml: ## venv plus locked torch/transformers for C05 embeddings
	uv sync --locked --extra ml
frontend-install: ## install locked frontend dependencies
	npm ci --prefix frontend
db-up: ## start both databases and wait for health
	$(COMPOSE) up -d --wait
db-down: ## stop databases; preserve volumes
	$(COMPOSE) down
db-restart: ## restart databases and wait for health
	$(COMPOSE) restart
	$(COMPOSE) up -d --wait
db-reset: ## DELETE the MariaDB and Neo4j volumes and start fresh (asks first)
	@read -p "Delete the database volumes? [y/N] " a; \
	if [ "$$a" = "y" ]; then $(COMPOSE) down -v && $(COMPOSE) up -d --wait; \
	else echo "Cancelled"; fi
db-shell: ## open SQL shell with configured credentials
	$(COMPOSE) exec db sh -c 'exec mariadb -u"$$MARIADB_USER" -p"$$MARIADB_PASSWORD" "$$MARIADB_DATABASE"'
check: ## real database connections, pinned version, my.cnf settings, native vector check
	$(PY) -m citehop.check
sql: ## run trusted SQL file: make sql FILE=sql/smoke.sql
	@test -n "$(FILE)" || (echo 'Set FILE=path/to/file.sql'; exit 1)
	$(PY) -m citehop.apply_sql "$(FILE)"
schema: ## create the core LitSearch tables and search_log (safe to rerun)
	$(PY) -m citehop.apply_sql sql/schema.sql
kg-schema: ## create the knowledge graph tables and kg_links view (safe to rerun; needs schema)
	$(PY) -m citehop.apply_sql sql/kg_schema.sql
inspect: ## card #9: download LitSearch and print its fields
	$(PY) scripts/inspect_litsearch.py
load-corpus: ## card #10: LitSearch papers, in-corpus citations, n_cited_by (needs inspect; safe to rerun)
	$(PY) -m citehop.load_corpus
load-questions: ## card #12: 597 queries, qrels, stratified 20/80 dev/test split, seed 42 (safe to rerun)
	$(PY) -m citehop.load_questions --seed 42
embed-papers: ## card #13: one BGE vector per paper into data/vectors/bge_base/ (needs venv-ml; DEVICE=cpu|mps|cuda)
	$(PY) -m citehop.embed_papers --device $(or $(DEVICE),cpu)
load-vectors: ## card #15: bulk load data/vectors/bge_base/, then add the cosine index (safe to rerun)
	$(PY) -m citehop.load_vectors
check-vectors: ## M3b checks: row count, local vs stored vectors, title self-check, EXPLAIN uses vx_emb
	$(PY) scripts/check_vectors.py
eval-papers: ## card #19: grade configs on dev into runs + results/litsearch/ (CONFIGS=P,A,B,C or all)
	$(PY) -m citehop.evaluate_papers --split dev --configs $(or $(CONFIGS),P,A,B,C)
scifact: ## card #20: SciFact nDCG@10 sanity check for the pinned model (target 74.04; DEVICE=cpu|mps)
	$(PY) scripts/scifact_check.py --device $(or $(DEVICE),cpu)
index-sweep: ## card #21: exact vs HNSW over M and ef_search on dev; rebuilds vx_emb, leaves M=16
	$(PY) scripts/index_sweep.py
enrich: ## card #12.7: authors, venues, missing years from Semantic Scholar (cached; safe to rerun)
	$(PY) -m citehop.enrich_s2
extract-concepts: ## cards #13.5, #14.5: local-model concepts with quote check (cached; resumable)
	$(PY) -m citehop.extract_concepts
load-concepts: ## card #15.5: concepts, aliases, paper_concepts, df, vx_concept, merge candidates
	$(PY) -m citehop.load_concepts --device $(or $(DEVICE),cpu)
tune: ## card #25: grid over rerank weights on dev only
	$(PY) -m citehop.experiment tune
freeze: ## card #25: apply the written rule and freeze the weights (once)
	$(PY) -m citehop.experiment freeze
test-run: ## card #26: the one test run of every config with frozen weights (refuses twice)
	$(PY) -m citehop.experiment test
main-table: ## cards #26, #27: paired bootstrap vs C and results/main_table.csv
	$(PY) -m citehop.experiment table
db-api-user: ## card #33: read-only API user (SELECT, INSERT on search_log, statement time limit); safe to rerun
	$(PY) -m citehop.db_users
api: ## run FastAPI on localhost (one development worker)
	$(PY) -m uvicorn citehop.api.main:app --reload --host 127.0.0.1 --port $(API_PORT)
api-types: ## regenerate OpenAPI JSON and frontend/lib/api/schema.d.ts after API schema changes
	$(PY) scripts/export_openapi.py
	npm --prefix frontend run api:types
frontend: ## run Next.js on localhost
	npm --prefix frontend run dev -- --port $(FRONTEND_PORT)
frontend-check: ## lint, typecheck, unit tests and production build
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck
	npm --prefix frontend test
	npm --prefix frontend run build
e2e: ## browser journey search → answer → citation → graph → dashboard (needs a running stack; one generator call)
	BASE=http://127.0.0.1:$(FRONTEND_PORT) npm --prefix frontend run e2e
test: ## backend smoke/unit tests without databases
	$(PY) -m pytest -m 'not db and not neo4j and not model'
test-db: ## MariaDB integration tests; set CITEHOP_TEST_DB_NAME to a DISPOSABLE database (needs db-up)
	$(PY) -m pytest -m db
test-model: ## real BGE tokenizer/model tests (needs venv-ml; downloads the pinned model once)
	$(PY) -m pytest -m model
test-graph: ## Neo4j tests; set CITEHOP_TEST_NEO4J_URI/_PASSWORD to a DISPOSABLE instance
	$(PY) -m pytest -m neo4j
graph-import: ## rebuild the Neo4j graph from MariaDB (explicit, never automatic)
	$(PY) -m citehop.graph import
graph-status: ## graph ready/stale/rebuilding/unavailable plus versions
	$(PY) -m citehop.graph status
embed-smoke: ## chunk + embed the 10 smoke articles (resumable; skips current work)
	$(PY) -m citehop.embed run --subset smoke
embed: ## chunk + embed every loaded article (resumable; skips current work)
	$(PY) -m citehop.embed run
embed-status: ## chunk coverage and stale rows for the active configuration
	$(PY) -m citehop.embed status
rag-validate: ## live search + generation check (3 generator calls; needs venv-ml and embedded corpus)
	$(PY) scripts/validate_rag.py
eval: ## C08 retrieval + answer evaluation into results/runs/<run_id>/ (needs venv-ml, embedded corpus, Ollama)
	$(PY) -m citehop.evaluate
graph-retrieval-eval: ## S02 experiment: graph-assisted vs core vector retrieval into results/experiments/s02/ (needs venv-ml, embedded corpus, ready graph)
	$(PY) -m citehop.graph_retrieval eval
security-check: ## card #38: no SQL built from text, no known vulnerable Python packages
	$(PY) scripts/check_sql_safety.py
	uvx --from pip-audit==2.9.0 pip-audit --strict --require-hashes --disable-pip -r requirements.txt \
		--ignore-vuln PYSEC-2026-217  # big5 escaping in Connector/C: not used, see docs/SECURITY.md
lint: ## Python lint
	.venv/bin/ruff check citehop tests scripts/check_persistence.py scripts/search_fixture.py scripts/validate_rag.py \
		scripts/export_openapi.py scripts/smoke_api.py scripts/inspect_litsearch.py \
		scripts/check_vectors.py scripts/scifact_check.py scripts/index_sweep.py \
		scripts/cpu_requirements.py scripts/golden.py scripts/load_test.py scripts/check_sql_safety.py
locks: ## explicitly refresh Python lock and pip exports after dependency changes
	uv lock
	uv export --no-dev --no-emit-project -o requirements.txt
	uv export --no-emit-project -o requirements-dev.txt
	uv export --no-dev --extra ml --no-emit-project -o requirements-ml.txt

# --- production (M8, cards #35 to #43) -----------------------------------------------------
PROD = docker compose --env-file .env -f docker/prod/docker-compose.yml $(if $(CITEHOP_NETWORK),-f docker/prod/network-external.yml)
prod-build: ## card #35: build the api (model baked in) and app images
	$(PROD) build
prod-up: ## card #35: start db, api, app, caddy and wait until all are healthy (safe to rerun)
	$(PROD) up -d --build --wait
prod-down: ## stop the production stack (volumes kept)
	$(PROD) down
prod-health: ## container health of the production stack
	$(PROD) ps --format 'table {{.Service}}\t{{.Status}}'
prod-db-user: ## card #33: create the read-only API user inside the production database
	$(PROD) run --rm --no-deps -e DB_ROOT_PASSWORD api python -m citehop.db_users
backup: ## card #36: dump the dev database to backups/ with checksums and row counts (DB=dev|prod)
	scripts/backup.sh $(or $(DB),dev)
restore-drill: ## card #36: restore the newest backup into a throwaway server and run the golden queries
	scripts/restore_drill.sh $(BACKUP)
golden: ## card #36: record the golden query answers from the live dev database
	$(PY) scripts/golden.py record
load-test: ## card #37: load test the API at API_URL (default http://127.0.0.1:8000) against the written budget
	$(PY) scripts/load_test.py --url $(or $(API_URL),http://127.0.0.1:8000)
