# Traps

Things that fail quietly. Each trap has a symptom, a cause and a fix. Add a trap when you lose time to one. The bootstrap list (CITEHOP_BOOTSTRAP.md 5.8) is filled in as the migration phases reach it.

## HNSW WHERE filter returns fewer than k rows

- **Symptom:** a vector query with a `WHERE` clause returns fewer rows than its `LIMIT`, with no error.
- **Cause:** on MariaDB 11.8.9 the vector index returns a bounded candidate list (sized by `mhnsw_ef_search`, default 20). `WHERE` is applied to that list afterwards. Observed on the fixture database with `FORCE INDEX (vx_chunks_embedding) WHERE article_id = X` for an article with 3 chunks: `LIMIT 3` returned 1 row, `LIMIT 5` returned 2, and `LIMIT 50` returned 3. A filtered indexed query filters a global top-k.
- **Fix:** use the index only for unfiltered vector search. Any query with a predicate uses `IGNORE INDEX` and an exact cosine scan over the eligible rows. See [RETRIEVAL.md](history/RETRIEVAL.md#why-filtered-vector-search-does-not-use-the-hnsw-index).

## FULLTEXT ignores two-letter words

- **Symptom:** `MATCH ... AGAINST('ML')` finds nothing, while `LIKE` or `REGEXP` finds the word.
- **Cause:** InnoDB skips tokens shorter than `innodb_ft_min_token_size` (default 3). The setting only applies when the FULLTEXT index is built, so changing it does not touch an existing index.
- **Fix:** `docker/my.cnf` sets `innodb_ft_min_token_size = 2`. After changing it, rebuild every table that has a FULLTEXT index, for example `ALTER TABLE chunks FORCE`. A full rebuild keeps the vector index in place, so it adds no index after the vector index. In M1, `ML` went from 0 to 20 FULLTEXT hits on `chunks`. CI does not load `my.cnf`, so CI runs with the default.
- **Note:** MariaDB FULLTEXT ranking is not BM25. Call it "MariaDB full-text".

## Docker `lts` or `latest` tag

- **Symptom:** the server version changes after a pull, and results or query plans change with it.
- **Cause:** the `lts` tag moved to 12.3.
- **Fix:** pin `mariadb:11.8.9` in compose and CI. `make check` fails on any other version.

## Integer division is a rounded DECIMAL

- **Symptom:** RRF scores tie that should not, and SQL grades differ from Python in the sixth decimal.
- **Cause:** in MariaDB `1 / (60 + r)` is a DECIMAL with 4 extra digits (`0.0328`), not a double.
- **Fix:** write `1e0 / (60 + r)` or `CAST(n AS DOUBLE)`. `sql/search/fused.sql`, `citehop.sql` and `grade.sql` do this; `tests/test_paper_search_db.py` checks SQL RRF against exact Python fractions.

## Default ef_search misses true neighbours

- **Symptom:** a paper that exact search ranks first is missing from the indexed top 5.
- **Cause:** `mhnsw_ef_search` defaults to 20. On the full corpus some true neighbours fall outside that candidate list (2 of 100 in the M3b title check).
- **Fix:** card #21 sweeps M and ef_search on dev and records the setting in DECISIONS. `sql/search/vector_exact.sql` (`IGNORE INDEX (vx_emb)`) is the ground truth.

## Garbage titles in LitSearch

- **Symptom:** embedding a title as a query raises `ModelLimitError`.
- **Cause:** some `corpus_clean` titles are text extraction errors, up to 8,560 characters. 6,760 titles are empty.
- **Fix:** paper inputs truncate at 512 tokens (`embed_papers.py`). Checks that use titles as queries keep titles under 300 characters.

## Wrong vector length returns random rows

- **Symptom:** vector search returns plausible-looking but unrelated papers, with no error.
- **Cause:** a vector of the wrong length or dtype is still bytes to MariaDB.
- **Fix:** every vector goes through `load_vectors.to_bytes`, which checks 768 values, finiteness and `<f4`.

## Recursive CTE without a depth limit

- **Symptom:** a citation walk runs for minutes or fills memory.
- **Cause:** citations branch fast and the graph has cycles.
- **Fix:** `walk` in `sql/search/citehop.sql` stops at `depth < LEAST(hops, 2)` in both recursive parts. Cast the anchor columns (`CAST(0 AS UNSIGNED)`, `CAST(... AS DOUBLE)`) so the recursive rows are not truncated to the anchor type.

## Optimizer statistics say the vector table is empty

- **Symptom:** graph configs take 2 to 5 s instead of under 1 s. EXPLAIN shows a full scan of `emb_bge_base` where a primary key lookup is expected. The results are the same.
- **Cause:** `information_schema.TABLES.TABLE_ROWS` is 0 for the table. Seen on 2026-12-03 after the server crashed and restarted; the exact trigger is not known.
- **Fix:** `ANALYZE TABLE emb_bge_base`. It changes no data. `make load-vectors`, `make load-concepts` and every evaluation run do it.

## Full-text search returns nothing after a crash

- **Symptom:** db tests fail because keyword search finds no rows in the test database. `CHECK TABLE` says OK.
- **Cause (likely):** after a crash InnoDB can reuse full-text document ids that are still on the table's deleted list, so new rows are filtered out. It needs a table that is emptied and refilled, like the test fixture.
- **Fix:** `ALTER TABLE papers FORCE` rebuilds the table. The fixture in `tests/test_paper_search_db.py` does it. The dev `papers` table was checked against a word scan and was fine.

## kg_links cannot use an index (M8)

The view builds node ids with `CONCAT('paper:', id)`, so `WHERE a = 'paper:110'` scans every
branch: 0.85 s per lookup on the full data. `sql/graph/neighbors.sql` returns the same rows but
filters each branch on its own indexed column, with the ids bound as JSON arrays through
`JSON_TABLE` (about 0.1 s per hop for a whole frontier). Keep the view for reading and
explaining; never filter it by node id on a request path.

## max_statement_time errors look like a lost connection (M8)

A query stopped by `max_statement_time` raises `OperationalError` "Query execution was
interrupted (max_statement_time exceeded)", and sometimes `InternalError` "Operation was
interrupted". Both are a time limit, not an outage: the API maps them to 504 `query_timeout`,
not 503.

## COMPOSE_PROJECT_NAME overrides `name:` in a compose file (M8)

`.env` sets `COMPOSE_PROJECT_NAME` for the dev stack. Docker Compose lets that variable win over
the `name: citehop-prod` line in `docker/prod/docker-compose.yml`, so the prod `db` service would
land in the dev project and replace the dev database container. Always pass
`-p citehop-prod`; the make targets and scripts do.

## SET SESSION with a bound value

`init_command` in a connection pool would need the statement limit formatted into SQL. Instead
`citehop.db.pooled()` runs `SET SESSION max_statement_time = ?` with the value bound on every
checkout. The cost is one round trip per request.

## Chinese concept names share one vector

- **Symptom:** `results/litsearch/concept_merge_candidates.csv` pairs unrelated Chinese names at cosine 1.0000, for example 功能语言学 (functional linguistics) and 形式语言学 (formal linguistics).
- **Cause:** concept name vectors come from `bge-base-en-v1.5`, an English model. Different Chinese names get the same vector. 349 of the 397 pairs at 1.0000 are two Chinese names. See [RESULTS](RESULTS.md#concept-merge-candidates-155).
- **Fix:** `merge_candidates()` in `citehop/load_concepts.py` skips names with a CJK character, so they no longer reach the review file. The committed CSV still has them until `make load-concepts` runs again. Exact-name merging (D-21) is not affected.
