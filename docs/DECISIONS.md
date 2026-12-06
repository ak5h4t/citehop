# Decisions

One entry per decision. Newest last. Format:

```markdown
## D-<n> <title>
- Date: YYYY-MM-DD
- Decision: one sentence.
- Why: two sentences.
- Alternatives: what we did not pick.
```

## D-1 MariaDB 11.8.9 pinned

- Date: 2026-09-29
- Decision: compose and CI use `mariadb:11.8.9`. `make check` fails on any other version.
- Why: the `lts` tag moved to 12.3. 11.8.9 fixes cosine recall after a restart.
- Alternatives: `lts` or `latest` (the version can change under us).

## D-2 LitSearch as the benchmark

- Date: 2026-11-29
- Decision: grade on LitSearch (`princeton-nlp/LitSearch`, revision `9573fb28`), 64,183 papers and 597 questions.
- Why: it ships the answer key and the citation links inside the corpus. MIT licence.
- Alternatives: the prototype's 100 Wikipedia articles and 30 unreviewed questions (kept as history).

## D-3 Semantic Scholar corpusid as the primary key

- Date: 2026-11-29
- Decision: `papers.corpusid` is the LitSearch `corpusid`, used in every table.
- Why: questions, citations and Semantic Scholar enrichment all use it. No mapping table.
- Alternatives: a surrogate auto-increment key.

## D-4 bge-base-en-v1.5, 768 dimensions, cosine

- Date: 2026-11-29
- Decision: `BAAI/bge-base-en-v1.5` at revision `a5beb1e3`, CLS pooling, L2 norm, BGE query instruction on questions.
- Why: the prototype already pinned it, and SciFact nDCG@10 reproduces the published 74.04 exactly (RESULTS).
- Alternatives: larger models (slower on CPU, no GPU budget).

## D-5 One vector table per model

- Date: 2026-11-29
- Decision: vectors live in `emb_bge_base`, not on `papers`.
- Why: MariaDB allows one vector index per table. A second model is a second table.
- Alternatives: a `VECTOR` column on `papers`.

## D-6 Vector indexes after bulk load

- Date: 2026-11-29
- Decision: `load_vectors.py` inserts all rows, then adds `vx_emb` (M=16, cosine). No index in schema files.
- Why: one bulk HNSW build took 36 s for 64,183 vectors. Row-by-row inserts into a live HNSW index are far slower.
- Alternatives: index in `schema.sql` (the prototype did this).

## D-7 Keyword baseline is "MariaDB full-text"

- Date: 2026-11-29
- Decision: config A is `MATCH ... AGAINST` in natural language mode, called "MariaDB full-text", never BM25.
- Why: InnoDB ranking is not BM25. On dev it scores far below the published BM25 number.
- Alternatives: calling it BM25.

## D-8 Dev/test split 20/80, stratified, seed 42

- Date: 2026-11-29
- Decision: 20 % dev inside each (kind, origin) stratum with `random.Random(42)`: 119 dev, 478 test.
- Why: enough dev questions to tune, and every stratum is in both splits. Reproducible on any machine.
- Alternatives: the LitSearch split by source set.

## D-9 LLM concepts must quote the abstract

- Date: 2026-11-29
- Decision: a paper-concept link is stored only with a quote found literally in the abstract (M6).
- Why: unquoted links cannot be checked and LLMs invent concepts.
- Alternatives: trust the model output.

## D-10 found_via is a SET

- Date: 2026-11-29
- Decision: `runs.found_via` is `SET('kw','vec','cite','concept','author')`.
- Why: one paper can be found by keyword, meaning and citations at once, and the report counts papers found only via the graph.
- Alternatives: one method string per hit (the prototype).

## D-11 One vector per paper, title and abstract

- Date: 2026-11-29
- Decision: embed `"{title}\n\n{abstract}"` once per paper, no chunks. When both are empty (6,197 papers), embed the first 2,000 characters of `full_paper`. Inputs over 512 tokens (2,769) are truncated.
- Why: qrels label papers and LitSearch uses title and abstract. Without the fallback, 6,197 papers would share one identical vector and crowd the HNSW graph.
- Alternatives: chunked full text; leaving empty papers without a vector (breaks the one-row-per-paper rule).

## D-12 Embeddings computed locally

- Date: 2026-11-29
- Decision: the 64,183 paper vectors were made on Apple MPS (`make embed-papers DEVICE=mps`, 762 s). The Colab notebook runs the same module and is kept as an option.
- Why: free, and the vectors match the CPU query embedder (cosine 1.000000 on 5 papers).
- Alternatives: the free Colab T4 (the bootstrap plan).

## D-13 Year from corpus_s2orc

- Date: 2026-11-29
- Decision: `papers.year` comes from the `year` column of `corpus_s2orc`, read column-wise (no full download). 458 papers have no year.
- Why: `corpus_clean` has no year, and S2 enrichment (M6) needs an API key.
- Alternatives: wait for M6.

## D-14 Self-citations dropped

- Date: 2026-11-29
- Decision: `load_corpus` drops the 100 citations from a paper to itself.
- Why: they add a loop of length 0 to every walk and inflate `n_cited_by`.
- Alternatives: keep them and filter in every query.

## D-15 Title self-check threshold

- Date: 2026-11-29
- Decision: the M3b title self-check passes at 90 % rank 1 with exact search, not 100 %.
- Why: the misses are near-duplicate papers (for example "Adversarial machine learning at scale" beats "Intriguing properties of adversarial training at scale"), and exact search ranks them the same way. Needs a human OK, since the handoff Check said rank 1.
- Alternatives: rank 1 for every sampled paper.

## D-16 Configs D to J as built in M4

- Date: 2026-11-29
- Decision: D raw 1-hop (unweighted, undamped), E weighted 1-hop, F = E + damping, G = E + shared references, H = E + cited together, I = E at 2 hops, J = E + popularity term. Popularity (`c`) is used only in J. Seeds: top 10 of RRF over keyword 100 + meaning 100. Graph-only candidates: best 200.
- Why: it matches the design page ablation table, one change per config.
- Alternatives: damping on by default (the bootstrap signature); M7 can switch E to F if dev says so.

## D-17 Vector index M=16, default ef_search

- Date: 2026-11-29
- Decision: keep `vx_emb` at M=16 and the default `mhnsw_ef_search` (20). No `my.cnf` change.
- Why: on 119 dev questions M=16 reaches recall@100 0.97 against exact search at every ef_search, at about 4 ms p50 vs 133 ms exact. At k = 100, ef_search 20 to 80 return identical results, because the search keeps at least `LIMIT` candidates.
- Alternatives: M=6 (never reaches 0.95 at k = 100), M=32 (0.996, but a 148 s build and 6 to 7 ms per query), ef_search 320 (0.993, 5.4 ms). Source: `make index-sweep`, `results/litsearch/index_sweep.json`.

## D-18 Semantic Scholar without an API key

- Date: 2026-11-29
- Decision: enrich authors, venues and missing years through the keyless Graph API batch endpoint (500 papers per call). `S2_API_KEY` is still sent when set.
- Why: the key was empty, and Danial chose the free keyless path over waiting for one (2026-11-29). 129 calls fit the shared rate limit with a pause and backoff on 429.
- Alternatives: wait for a key (faster, the handoff default), skip authors (drops config L).

## D-19 Concept extraction with a local model

- Date: 2026-11-29
- Decision: extract concepts with the local Ollama model `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-IQ3_XXS`, temperature 0, seed 0, thinking off, 200 output tokens, `kind|span` lines. The model was already installed; nothing was downloaded or paid for.
- Why: Danial chose a free local model over a paid API (2026-11-29). Cost is 0; the price is time (about 1.1 s per abstract on this Mac, one request at a time).
- Alternatives: a paid API after a cost estimate (the handoff default), a smaller local model (faster but would need a download), no concepts (drops config K).

## D-20 One relation per concept kind

- Date: 2026-11-29
- Decision: `paper_concepts.relation` follows the kind: method = `uses`, task = `addresses`, dataset and metric = `evaluates_on`. `proposes` is not used.
- Why: telling "proposes" from "uses" needs a second judgment per span, which doubles output tokens on a slow local model. Config K only needs the link, not the relation.
- Alternatives: ask the model for the relation too (about 2x the run time).

## D-21 Gold set waived, exact-name merges only

- Date: 2026-11-29
- Decision: no 50-abstract gold set and no human merge review. Concepts merge only when kind and normalized name match (case, accents, edge punctuation, spaces). Name-vector pairs with cosine >= 0.95 go to `results/litsearch/concept_merge_candidates.csv` but are not applied.
- Why: Danial waived the gold set (2026-11-29), so no human checks extraction quality or merges. Exact-name merging cannot join two different concepts by mistake; meaning-based merges can, so they wait for a human.
- Alternatives: the handoff plan (two labellers, agreement score, pass bar, reviewed merges).
- Limit: extraction precision and recall are unmeasured. Quote verification still guarantees every stored concept appears in its abstract.

## D-22 Frozen rerank weights (M7)

- Date: 2026-12-03
- Decision: the weights below, chosen on the 119 dev questions only and frozen in `results/litsearch/m7/decision.json` before the test run. `make freeze` refuses a second time.
- Why: the rule was written before tuning (`RULE` in `citehop/experiment.py`): best J = (Recall@5 specific + Recall@20 broad) / 2, ties to the smaller b, then the smaller c.
- Alternatives: the untuned defaults (a = 0.7, b = 0.2, c = 0.1 for J).
- Limit: config L was tuned before the concepts were loaded and K after. Neither uses the other's data.

| Config | a | b | c |
|---|---|---|---|
| D | 1.0 | 0.0 | 0.0 |
| E | 1.0 | 0.0 | 0.0 |
| F | 1.0 | 0.0 | 0.0 |
| G | 0.85 | 0.15 | 0.0 |
| H | 0.95 | 0.05 | 0.0 |
| I | 0.85 | 0.15 | 0.0 |
| J | 0.85 | 0.05 | 0.1 |
| K | 0.9 | 0.1 | 0.0 |
| L | 1.0 | 0.0 | 0.0 |

## D-23 Hop count and query prefix (M7)

- Date: 2026-12-03, written after the test run. The reasons use dev numbers and code only.
- Decision: 1 hop stays the default. The bge query instruction stays on for questions and off for papers.
- Why: at tuned weights I (2 hops) has a higher dev J than E (0.5785 against 0.5358) but costs about 3,045 ms p50 on dev against 428 ms for E. The instruction is the one the model card recommends for queries, and every run so far used it.
- Alternatives: 2 hops with a smaller frontier. Not tried. It would need a new dev run and cannot be confirmed on the test split, which is used up.
- Limit: no run without the query instruction was made, so its effect was not measured.

## D-30 Graph view reads kg_links rows through indexed branches (M8)
- Decision: `/graph/{node}` runs `sql/graph/neighbors.sql`, which returns exactly the `kg_links` rows of a node set, branch by branch on indexed columns. Paths use breadth-first search over the same query, at most 4 hops.
- Why: the view itself is not indexable (TRAPS). A recursive CTE over it would scan the whole edge list per level.
- Alternatives: a materialized edge table with an index on the string id (one more table to keep in sync); Neo4j (removed: a second database).
- Status: done.

## D-31 The API signs in as a read-only user with a statement limit (M8)
- Decision: `citehop_api` has SELECT on the database and INSERT on `search_log` only, with `MAX_STATEMENT_TIME` = `API_STATEMENT_SECONDS` (5). Connections come from one pool per process.
- Why: least privilege; one slow graph or full-text query cannot hold a connection for long.
- Status: done; created with `make db-api-user`.

## D-32 search_log keeps a keyed hash of the query (M8, M2 decision 1)
- Decision: HMAC-SHA256 under `SEARCH_LOG_KEY` of the trimmed, lower-cased, space-collapsed query. No key, no row.
- Why: a plain SHA-256 of a short query can be guessed back from a word list; a keyed hash cannot without the key.
- Alternatives: plain SHA-256; storing nothing.
- Status: done. Needs human OK: the key rotation policy (a new key makes old and new rows incomparable).

## D-33 The Wikipedia corpus code is removed, its tables are kept (M8)
- Decision: the loaders, chunk search, chunk answers and article routes are removed. No table is dropped. `sql/corpus_schema.sql` is removed, so new databases do not get the tables.
- Why: nobody kept the corpus as a demo (audit decision 1); dropping data needs a human (rule 17).
- Status: done. Needs human OK: whether to `DROP` `corpus_versions`, `articles`, `article_categories`, `article_links`, `chunks` and `embedding_configs` from the existing databases.

## D-34 One mariadb driver advisory is ignored (M8)
- Decision: `pip-audit` ignores PYSEC-2026-217 (big5 escaping in Connector/C).
- Why: CiteHop binds every value and uses utf8mb4; no fixed driver version exists yet. See SECURITY.md.
- Status: open until a fixed `mariadb` release exists; upgrading the pinned driver needs a human OK.

## D-35 The API loads the embedding model before it takes requests (M8)

- Decision: `CITEHOP_WARM_EMBEDDER=1` runs one query through the model in each worker at startup. Production compose sets it; the default is off, so tests and keyword-only use never load the model.
- Why: a worker that loaded the model on its first request kept clients waiting past their 30 s timeout once (RESULTS.md).
- Status: done.

## D-36 Keyword search uses BM25 stored in MariaDB

- Decision: a new table `bm25_postings` holds the BM25 weight of every (term, paper). `sql/search/bm25.sql` sums them for the query terms, which come in as one bound JSON array. Configs M and N use it. A and C keep MariaDB full-text, side by side (rule 4).
- Why: MariaDB full-text in natural language mode is not BM25. On dev it found 0.25 Recall@5, a plain BM25 0.545. It also took about 100 ms, BM25 8 ms. With the weak keyword list, fusing it with meaning made results worse than meaning alone.
- Status: done. Graded on dev only.

## D-37 Config R rescores the top 30 with a cross-encoder

- Decision: `BAAI/bge-reranker-base` (MIT), pinned at revision `2cfc18c`, reads the question with the title and abstract of N's top 30. The final order is RRF of the reranked order (counted twice) and N's order. Half precision on a GPU. The production image bakes the weights in.
- Why: 83 % of dev gold papers are in the BM25 plus meaning top 100, so ordering was the gap. R lifts dev Recall@5 from 0.585 (N) to 0.710. Pool 50 added almost nothing for 1.1 s.
- Cost: about 220 ms on Apple MPS, 1.3 to 2.3 s on CPU. So R is a choice on the Search page, not the default.
- Approved by the project owner in chat on 2026-12-06 (new model, rule 17).
- Status: done. Graded on dev only.

## D-38 The app's default config is N

- Decision: the Search page and the API default to N. M replaces A as "Keyword" and N replaces C as "Fused" on the Search page. A to L and P stay in the API and the graded record.
- Why: the agreed rule was the fastest config that is at least as good as E on dev. N beats tuned E on all four dev metrics (R@5 0.585 vs 0.517, R@20 0.505 vs 0.473, nDCG@10 0.491 vs 0.399, MRR 0.460 vs 0.358) at 13 ms instead of 572 ms. Citation paths still show with CiteHop (E).
- Status: done. This settles the "default config" part of the open item below.

## Open

- Which weights the product serves for D to L. The default config is now N (D-38); D to L still use the untuned defaults (a = 0.7, b = 0.2). The graded numbers use the frozen weights of D-22. With those, E has b = 0 and is a pure meaning rerank. Needs a human choice. Nothing was changed after the test run.
