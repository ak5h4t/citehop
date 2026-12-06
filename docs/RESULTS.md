# Results

Every number has the command or SQL that produced it. Measured on an Apple M6 laptop, MariaDB 11.8.9 in local Docker. Prototype (Wikipedia) results stay in [EVALUATION.md](history/EVALUATION.md) and `results/runs/`; they are history, not graded numbers.

## Load counts (#10, #12)

| Table | Rows | Command |
|---|---|---|
| papers | 64,183 | `make load-corpus` |
| citations | 344,603 (344,703 minus 100 self-citations) | `make load-corpus` |
| sum of `n_cited_by` | 344,603 | `SELECT SUM(n_cited_by) FROM papers` |
| papers with a year | 63,725 | `SELECT COUNT(year) FROM papers` |
| queries | 597 (119 dev, 478 test) | `make load-questions` |
| qrels | 639, all pointing at loaded papers | `make load-questions` |

Both loaders were run twice; the second run changed nothing.

## Enrichment from Semantic Scholar (#12.7)

`make enrich` (keyless batch API, D-18), 129 calls of 500 ids, 1,156 s. Responses cached in `data/raw/s2/`.

| Measure | Value | Share of 64,183 papers |
|---|---|---|
| Papers S2 returned | 62,601 | 97.5 % |
| Papers with at least one author | 62,411 | 97.2 % |
| `paper_authors` rows / distinct authors | 214,603 / 74,586 | |
| Authors without an S2 id (skipped) | 47 | |
| Authors past position 127 (cut, TINYINT) | 300 | |
| Papers with a venue / distinct venues | 60,470 / 871 | 94.2 % |
| Papers with a year after enrichment | 64,171 (63,725 from S2ORC + 446 from S2) | 99.98 % |

Venue names are S2's `publicationVenue.name`, else its `venue` string, cut to 200 characters. No other cleaning (D-18).

## Concept extraction (#14.5)

`make extract-concepts` (local model, D-19). Not measured: precision and recall, because the gold set was waived (D-21). Cost: 0.

| Measure | Value |
|---|---|
| Abstracts with a reply | 56,194 of 56,194 |
| Concept lines kept | 369,633 (6.6 per abstract) |
| Rejected: quote not in the abstract | 13,820 (3.5 % of all lines) |
| Rejected: longer than 6 words | 5,455 |
| Rejected: more than 8 lines | 3,889 |
| Rejected: bad format or kind | 61 |
| Merge candidates written, not applied | 5,000 pairs (3,128 method, 855 task, 735 dataset, 282 metric) |

## Concept coverage (#15.5)

`make load-concepts DEVICE=mps`, 367 s the first time. A second run added 0 concepts and wrote the same candidates file.

| Measure | Value |
|---|---|
| Concepts | 212,428 (101,331 method, 47,524 dataset, 43,957 task, 19,616 metric) |
| Concepts in one paper only (no signal in K) | 182,294 (86 %) |
| Concepts in 2 to 1,000 papers (used by K) | 30,131 |
| Concepts in more than 1,000 papers (skipped) | 3: accuracy, performance, machine translation |
| `paper_concepts` rows | 369,615 |
| Rows whose evidence quote is not in the abstract | 0 |
| Papers with a concept | 56,091 of 64,183 (87.4 %) |
| Papers with a concept K can use | 53,453 (83.3 %) |
| Papers with an author (used by L) | 62,411 (97.2 %) |
| `concept_aliases` rows | 201,518 |

## Concept merge candidates (#15.5)

`results/litsearch/concept_merge_candidates.csv` lists same-kind concept pairs whose name vectors have cosine >= 0.95. It keeps the best 5,000 pairs, so it stops at cosine 0.9855: pairs from 0.95 to 0.9855 are not listed. No pair from this file is applied (D-21).

| Measure | Value |
|---|---|
| Pairs in the file | 5,000 (cosine 0.9855 to 1.0000) |
| Pairs that print as 1.0000 | 397 |
| of those, two names in Chinese characters | 349 |
| of those, a Chinese name and `SENĆOŦEN` | 2 |
| of those, Latin names that differ only in case and inner spaces | 46 |
| Pairs in the file with two names in Chinese characters | 505 (319 method, 132 task, 32 metric, 22 dataset) |
| Latin pairs in the file that differ only in case and inner spaces | 69 |

Two findings:

1. **Chinese names collide.** The name vectors come from `bge-base-en-v1.5`, an English model. Different Chinese names get the same vector. Example: 功能语言学 (functional linguistics) and 形式语言学 (formal linguistics) score 1.0000. Merging these pairs would join unrelated concepts. See [TRAPS](TRAPS.md#chinese-concept-names-share-one-vector).
2. **The exact-name rule misses spacing variants.** `normalize()` in `citehop/load_concepts.py` collapses runs of spaces but keeps single ones. So `CNN / Daily Mail dataset` and `CNN/Daily Mail dataset`, or `P @1` and `P@1`, stay two concepts. All 46 Latin pairs at 1.0000 are this case.

Counted from the committed CSV with Python. A name counts as Chinese when it has a character whose Unicode name starts with `CJK`. Two names differ only in spacing when they match after lower-casing and removing all whitespace.

## Dev split, BM25 and reranking (D-36, D-37, D-38)

Run `20261206T012606Z-dev`: `CITEHOP_RERANK_DEVICE=mps make eval-papers CONFIGS=B,C,M,N,R`.
119 dev questions. `sql/grade.sql` and `citehop/metrics.py` agree. E and K are the tuned dev
numbers from the section below. Latency is the retrieval call without embedding the question.
The test split was not run again (rule 12), so these configs have no test numbers.

| Config | What | R@5 specific | R@20 broad | nDCG@10 | MRR | p50 ms |
|---|---|---|---|---|---|---|
| C | full-text + meaning, RRF | 0.517 | 0.430 | 0.400 | 0.363 | 90 |
| E | C + weighted 1-hop (tuned) | 0.517 | 0.473 | 0.399 | 0.358 | 572 |
| K | E + concepts (tuned) | 0.574 | 0.538 | 0.410 | 0.369 | 753 |
| B | meaning only | 0.619 | 0.441 | 0.468 | 0.431 | 1 |
| M | BM25 only | 0.545 | 0.366 | 0.416 | 0.391 | 8 |
| **N** | **BM25 + meaning, RRF (default)** | **0.585** | **0.505** | **0.491** | **0.460** | **13** |
| **R** | **N + cross-encoder on the top 30** | **0.710** | **0.505** | **0.525** | **0.483** | **220** |

- MariaDB full-text alone: R@5 0.250 on dev. BM25 on the same text: 0.545.
- Candidate recall: the union of BM25 and meaning top 100 holds 83 % of dev gold papers; meaning
  alone 77 %.
- R@20 is the same for N and R: R only reorders N's top 30.

How R was chosen (dev, MPS unless noted):

| Variant | R@5 | R@20 | nDCG@10 | p50 ms |
|---|---|---|---|---|
| rerank only, pool 20 | 0.688 | 0.505 | 0.506 | 471 |
| rerank only, pool 30 | 0.699 | 0.505 | 0.499 | 718 |
| rerank only, pool 50 | 0.676 | 0.409 | 0.492 | 1,106 |
| rerank only, pool 30, 256 tokens | 0.676 | 0.505 | 0.500 | 387 |
| rerank only, pool 30, half precision | 0.699 | 0.505 | 0.499 | 225 |
| RRF of reranked x1 and N, pool 30 | 0.676 | 0.505 | 0.518 | 697 |
| **RRF of reranked x2 and N, pool 30 (R)** | **0.710** | **0.505** | **0.525** | 701 (225 in half precision) |
| RRF of reranked x2 and N, pool 50 | 0.710 | 0.505 | 0.527 | 1,101 |
| rerank only, pool 30, CPU | 0.699 | 0.505 | 0.499 | 2,322 |

## Test split, all configs, frozen weights (#25, #26, #27)

Run `20261203T022049Z-test`: one run, 478 test questions (354 specific, 124 broad). The weights were frozen on dev first (D-22, commit `03af0f9`). `sql/grade.sql` and `citehop/metrics.py` agree. Full table: `results/main_table.csv` (`make main-table`). Latency is the whole retrieval call (SQL plus any fusion in Python); embedding the question is not included.

| Config | What it is | Recall@5 (n=354) | Recall@20 (n=124) | nDCG@10 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|
| A | keyword only (MariaDB full-text) | 0.162 | 0.295 | 0.115 | 0.082 | 153 | 348 |
| B | meaning only (HNSW, cosine) | 0.535 | 0.592 | 0.437 | 0.402 | 3 | 10 |
| C | A + B fused with RRF in SQL | 0.534 | 0.588 | 0.395 | 0.347 | 130 | 256 |
| D | C + raw 1-hop neighbours | 0.544 | 0.600 | 0.444 | 0.409 | 608 | 1175 |
| E | C + weighted 1-hop | 0.544 | 0.600 | 0.444 | 0.409 | 571 | 1166 |
| F | E + fame damping | 0.544 | 0.600 | 0.444 | 0.409 | 480 | 1030 |
| G | E + shared references | 0.542 | 0.642 | 0.453 | 0.413 | 3328 | 5851 |
| H | E + cited together | 0.544 | 0.611 | 0.452 | 0.413 | 572 | 973 |
| I | E at 2 hops | 0.561 | 0.614 | 0.464 | 0.427 | 3325 | 5878 |
| J | E + popularity prior | 0.531 | 0.633 | 0.463 | 0.425 | 442 | 791 |
| K | E + concept expansion (IDF-weighted) | 0.551 | 0.638 | 0.452 | 0.413 | 670 | 1111 |
| L | E + author expansion | 0.544 | 0.600 | 0.444 | 0.409 | 568 | 964 |
| P | prototype S01: keyword 50 + vector 50, Python RRF | 0.494 | 0.548 | 0.374 | 0.330 | 78 | 117 |

Difference to C, with the 95 % interval of a paired bootstrap (10,000 resamples, seed 42):

| Config | Recall@5 | Recall@20 | nDCG@10 | MRR |
|---|---|---|---|---|
| A | -0.371 (-0.422 to -0.322) | -0.293 (-0.378 to -0.210) | -0.280 (-0.308 to -0.253) | -0.265 (-0.294 to -0.237) |
| B | +0.001 (-0.042 to +0.045) | +0.004 (-0.060 to +0.069) | +0.042 (+0.014 to +0.069) | +0.055 (+0.025 to +0.085) |
| D | +0.010 (-0.033 to +0.052) | +0.012 (-0.048 to +0.073) | +0.049 (+0.022 to +0.076) | +0.062 (+0.032 to +0.092) |
| E | +0.010 (-0.033 to +0.052) | +0.012 (-0.048 to +0.073) | +0.049 (+0.022 to +0.076) | +0.062 (+0.032 to +0.092) |
| F | +0.010 (-0.033 to +0.052) | +0.012 (-0.048 to +0.073) | +0.049 (+0.022 to +0.076) | +0.062 (+0.032 to +0.092) |
| G | +0.009 (-0.037 to +0.055) | +0.054 (-0.016 to +0.125) | +0.057 (+0.027 to +0.087) | +0.066 (+0.033 to +0.099) |
| H | +0.010 (-0.034 to +0.054) | +0.023 (-0.038 to +0.083) | +0.057 (+0.030 to +0.084) | +0.066 (+0.037 to +0.096) |
| I | +0.027 (-0.015 to +0.069) | +0.026 (-0.035 to +0.089) | +0.068 (+0.042 to +0.095) | +0.080 (+0.048 to +0.112) |
| J | -0.003 (-0.048 to +0.044) | +0.045 (-0.024 to +0.115) | +0.068 (+0.040 to +0.097) | +0.078 (+0.047 to +0.110) |
| K | +0.017 (-0.028 to +0.062) | +0.050 (-0.015 to +0.117) | +0.057 (+0.029 to +0.085) | +0.066 (+0.034 to +0.096) |
| L | +0.010 (-0.033 to +0.052) | +0.012 (-0.048 to +0.073) | +0.049 (+0.022 to +0.076) | +0.062 (+0.032 to +0.092) |
| P | -0.040 (-0.068 to -0.014) | -0.040 (-0.081 to -0.008) | -0.021 (-0.035 to -0.009) | -0.017 (-0.028 to -0.007) |

Correct papers in the stored top 20 that neither keyword nor meaning search had in its candidates (`found_via` has no `kw` and no `vec`):

| Config | Such rows in the top 20 | Correct ones | All correct papers in the top 20 |
|---|---|---|---|
| D, E, F | 3 each | 0 | 338 |
| G | 302 | 3 | 354 |
| H | 6 | 0 | 343 |
| I | 64 | 0 | 353 |
| J | 69 | 0 | 347 |
| K | 50 | 1 | 351 |
| L | 1 | 0 | 338 |

The three in G are `cite` only. The one in K is `cite,concept`. This count was made after the test run from the stored `runs` rows, read-only:

```sql
SELECT r.config, COUNT(*), SUM(qr.corpusid IS NOT NULL)
FROM runs r JOIN queries q ON q.query_id = r.query_id
LEFT JOIN qrels qr ON qr.query_id = r.query_id AND qr.corpusid = r.corpusid
WHERE q.split = 'test' AND FIND_IN_SET('kw', r.found_via) = 0
  AND FIND_IN_SET('vec', r.found_via) = 0
GROUP BY r.config;
```

What the test run says:
- No config has a Recall@5 or Recall@20 gain over C whose interval excludes 0. K, G and J gain about 0.05 on Recall@20, but their intervals include 0.
- B and D to L beat C on nDCG@10 and MRR, and those intervals exclude 0. B has no graph, so most of that gain comes from ranking by meaning. No interval against B was computed, so this run does not show that the graph beats meaning alone.
- D, E, F and L have the same metrics. Tuning set b = 0, so their score is the meaning term only. They are not evidence for or against their graph signal.
- The answer to the research question on this data: citation links almost never bring in a correct paper that keyword and meaning search both missed. Where the graph helps, it reorders papers that were already candidates.
- P, the prototype recipe, is below C on all four metrics, and those intervals exclude 0.
- K was the best config at untuned weights on dev among C, E, K and L. On test it is not separable from C on recall.

Limits:
- Nothing was changed after these numbers were seen. There is one test run.
- There are 48 comparisons and no correction for many comparisons. Some intervals could exclude 0 by chance.
- The manifest says `dirty: true`. The run writes `test_run.json` before it reads the git state. After the run, `git diff 03af0f9` showed no change in `citehop/`, `sql/`, `docker/` or the Makefile.
- 119 dev questions are few (31 broad), so the tuned weights are noisy.
- Extraction precision and recall were not measured (D-21), so K may suffer from bad concepts.
- Latencies are indicative. 15 containers of another project ran on this Mac. G and I need about 3.3 s at p50.

## Dev split, configs K and L (#23.5, #23.6)

Run `20261203T021501Z-dev`: `make eval-papers CONFIGS=C,E,K,L`, 119 dev questions, untuned weights (a = 0.7, b = 0.2). `sql/grade.sql` and `citehop/metrics.py` agree.

| Config | Recall@5 (n=88) | Recall@20 (n=31) | nDCG@10 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
| C | 0.517 | 0.430 | 0.399 | 0.363 | 107 | 185 |
| E | 0.517 | 0.473 | 0.399 | 0.358 | 572 | 1074 |
| K | 0.574 | 0.538 | 0.410 | 0.369 | 753 | 1259 |
| L | 0.528 | 0.409 | 0.382 | 0.334 | 603 | 1057 |

- K beats C and E on Recall@5 and Recall@20 on dev. L does not help.
- The first run, `20261203T014247Z-dev`, gives the same Recall@5 and Recall@20 but its latencies are not valid: the optimizer statistics were stale (TRAPS.md) and tests ran at the same time. It is kept as a record.
- Other Docker containers and browsers ran on this Mac during these runs. Latencies are indicative.

## Embedding and title self-check (#13, #14)

| Measure | Value | Command |
|---|---|---|
| Papers embedded | 64,183 | `make embed-papers DEVICE=mps` |
| Time on Apple MPS | 762 s | `data/vectors/bge_base/manifest.json` |
| Inputs truncated at 512 tokens | 2,769 | same |
| Inputs from the `full_paper` fallback | 6,197 | same |
| Local CPU embedder vs stored vector, 5 papers | cosine 1.000000 each | `make check-vectors` |
| Title as query, rank 1, exact search | 91 / 100 | `make check-vectors` |
| Title as query, rank 1, HNSW (M=16, ef_search 20) | 89 / 100 | `make check-vectors` |
| Title as query, rank 1, with vs without query instruction (other sample) | 94 vs 90 / 100 | ad hoc, M3b session |

## Index build (#15)

| Measure | Value | Command |
|---|---|---|
| Bulk insert of 64,183 vectors | 2.0 s | `make load-vectors` |
| `ADD VECTOR INDEX vx_emb (emb) M=16 DISTANCE=cosine` | 35.7 s | `make load-vectors` |
| EXPLAIN of `sql/search/vector.sql` | key `vx_emb` | `make check-vectors` |
| EXPLAIN of `sql/search/citehop.sql` | `vx_emb`, `ft_title_abstract`, `k_cited`, `PRIMARY` | `tests/test_paper_search_db.py` (fixture), M4 session (full data) |

## SciFact sanity check (#20)

| Dataset | nDCG@10 | Target | Command |
|---|---|---|---|
| BEIR SciFact test, 300 questions, 5,183 abstracts, exact cosine | 74.04 | 74.04 (within 5) | `make scifact DEVICE=mps` -> `results/litsearch/scifact.json` |

## Index sweep (#21)

`make index-sweep` -> `results/litsearch/index_sweep.json`. 119 dev questions, k = 100, recall against `sql/search/vector_exact.sql` (exact p50 133.18 ms). Choice: M=16, default ef_search (D-17). At ef_search 10, the first rows include a cold cache.

| M | ef_search | build s | recall@10 | recall@100 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
| 6 | 10 | 7.2 | 0.905 | 0.826 | 6.86 | 19.49 |
| 6 | 20 | 7.2 | 0.934 | 0.866 | 4.14 | 6.6 |
| 6 | 40 | 7.2 | 0.934 | 0.866 | 3.51 | 5.09 |
| 6 | 80 | 7.2 | 0.934 | 0.866 | 3.89 | 5.48 |
| 6 | 160 | 7.2 | 0.945 | 0.897 | 3.82 | 6.15 |
| 6 | 320 | 7.2 | 0.970 | 0.934 | 4.22 | 6.83 |
| 16 | 10 | 35.3 | 0.978 | 0.966 | 7.38 | 37.36 |
| 16 | 20 | 35.3 | 0.982 | 0.970 | 3.89 | 5.67 |
| 16 | 40 | 35.3 | 0.982 | 0.971 | 3.69 | 5.5 |
| 16 | 80 | 35.3 | 0.982 | 0.971 | 3.54 | 5.27 |
| 16 | 160 | 35.3 | 0.992 | 0.983 | 4.19 | 7.61 |
| 16 | 320 | 35.3 | 0.995 | 0.993 | 5.42 | 8.96 |
| 32 | 10 | 148.5 | 0.991 | 0.983 | 8.31 | 77.15 |
| 32 | 20 | 148.5 | 0.999 | 0.996 | 6.96 | 12.31 |
| 32 | 40 | 148.5 | 0.999 | 0.996 | 6.12 | 10.9 |
| 32 | 80 | 148.5 | 0.999 | 0.996 | 6.09 | 10.75 |
| 32 | 160 | 148.5 | 1.000 | 0.998 | 7.28 | 12.39 |
| 32 | 320 | 148.5 | 1.000 | 0.999 | 9.49 | 14.66 |

## Search time with and without the index (#17)

| Query | p50 ms | p95 ms | Source |
|---|---|---|---|
| exact meaning search, top 100 | 133.18 | | index sweep |
| HNSW meaning search, top 100, M=16 | 3.5 to 3.9 | 5.3 | index sweep |
| config B, top 20 | 1 | 2 | dev run below |

## Dev split, configs P and A to J (#19)

Run `20261129T004004Z-dev`: `make eval-papers CONFIGS=all`. Manifest: `results/litsearch/20261129T004004Z-dev/manifest.json`. 119 dev questions, top 20 stored per question in `runs`. `sql/grade.sql` and `citehop/metrics.py` agree on every number. Weights untuned (a = 0.7, b = 0.2, c = 0.1); HNSW at M=16, default ef_search 20. Latency is the whole retrieval call (SQL plus any fusion in Python); embedding the question is not included.

| Config | What it adds | Recall@5 (specific, n=88) | Recall@20 (broad, n=31) | nDCG@10 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|
| P | prototype S01: keyword 50 + vector 50, Python RRF | 0.506 | 0.430 | 0.393 | 0.361 | 79 | 117 |
| A | keyword only (MariaDB full-text) | 0.250 | 0.172 | 0.140 | 0.112 | 76 | 120 |
| B | meaning only (HNSW, cosine) | 0.608 | 0.441 | 0.459 | 0.423 | 1 | 2 |
| C | A + B fused with RRF in SQL | 0.517 | 0.430 | 0.400 | 0.364 | 93 | 131 |
| D | C + raw 1-hop neighbours | 0.517 | 0.473 | 0.396 | 0.354 | 421 | 717 |
| E | C + weighted 1-hop | 0.517 | 0.473 | 0.396 | 0.354 | 428 | 768 |
| F | E + fame damping | 0.506 | 0.409 | 0.360 | 0.314 | 379 | 638 |
| G | E + shared references | 0.551 | 0.473 | 0.394 | 0.343 | 2977 | 5179 |
| H | E + cited together | 0.574 | 0.505 | 0.429 | 0.385 | 468 | 840 |
| I | E at 2 hops | 0.597 | 0.505 | 0.409 | 0.350 | 3045 | 5476 |
| J | E + popularity prior | 0.483 | 0.441 | 0.347 | 0.304 | 343 | 621 |

What dev says so far (untuned, not a claim):
- Meaning alone (B) is the strongest single config on Recall@5, nDCG@10 and MRR. Adding keyword (C) lowers it: MariaDB full-text (A) is weak on these long questions, so RRF lets its noise into the top 5.
- Citations help broad questions: Recall@20 rises from 0.430 (C) to 0.473 (E) and 0.505 (H, I).
- Fame damping (F) and the popularity term (J) both hurt, as the literature predicts for popularity.
- D and E grade the same. Their rankings differ in 510 of 2,380 rank slots, but seed similarities only range from 0.54 to 0.87, so weighting moves few gold papers.
- G and I cost about 3 s per question (the shared-reference self-join and the 2-hop walk). See card #27.
- These numbers are dev only. M7 tunes a, b, c and the hop count on dev, then runs test once.

## Production checks (M8, cards #35 to #37)

Measured on the same laptop, with the main thread's local concept extraction (Ollama) running at
the same time, so CPU was shared.

| Check | Result | Command |
|---|---|---|
| `make prod-up` | db, api, app, caddy healthy (on an existing network; this host's Docker address pool is full) | `CITEHOP_NETWORK=citehop-spokane-c14_default make prod-up` |
| prod images | api 1.19 GB (BGE model baked in, CPU torch), app 427 MB | `docker images` |
| non-root | api uid 10001, app `node` | `docker compose ... exec api id` |
| security headers through Caddy | HSTS, nosniff, `X-Frame-Options: DENY`, referrer policy | `curl -sI` |
| uptime probe | UP (api, web, one database read) | `scripts/uptime_check.sh http://127.0.0.1:8088` |
| API smoke through Caddy | search, paper, graph, path, stats, runs all answer | `scripts/smoke_api.py http://127.0.0.1:8088` |
| browser journey (`make e2e`, API and frontend on the host, no `GENERATE`) | 14 of 14 checks pass, 1440 and 390 px | `npm run e2e` |
| backup of the dev database | 240 MB in 39 s | `make backup DB=dev` |
| restore drill | restore 130 s into a throwaway server; 7 of 7 golden queries match | `make restore-drill` |
| restore into the prod database | 108 s | RUNBOOK "Restore into prod" |

Load test, 8 users with no think time for 60 s, 2 API workers, search mix E 60%, A 20%, B 20%:
`scripts/load_test.py`. The budget is the one in RUNBOOK. It was not changed.

| Run | Requests | search p50 | search p95 (budget 2,500) | paper p95 (300) | graph p95 (1,500) | list p95 (1,000) | errors (under 1%) | Within |
|---|---|---|---|---|---|---|---|---|
| prod stack through Caddy, before the rebase, extraction running on the same CPU | 627 | 1,007 | 4,074 | 45 | 44 | 95 | 6 (0.96%) | no |
| API on the host, dev database, no warm-up | 260 | 467 | 1,387 | 7 | 16 | 51 | 16 (6.2%) | no |
| API on the host, dev database, warm-up | 1,454 | 560 | 1,520 | 10 | 11 | 45 | 0 | yes |
| prod stack through Caddy, rebased code, warm-up | 1,358 | 632 | 1,655 | 8 | 10 | 37 | 0 | yes |

- The last row is `results/load_test.json`; the third is `results/load_test_host.json`.
- In the second row 16 requests failed at the client and the server logged no error. The API log has
  a 34 s gap while the second worker loaded the model on its first request, and the client gives up
  after 30 s. A rerun in the same process had no errors. Why the load
  took that long is not known. The API now loads the model before it takes requests when
  `CITEHOP_WARM_EMBEDDER=1`, which the production compose file sets.
- The first and last rows differ in three ways (no extraction running, rebased code, warm-up), so
  the cause of the improvement is not separated.
- The prod database is the copy from before M6, with no concepts. The search mix uses E, A and B, so
  K is not part of the budget.
