# Results

Every number has the command or SQL that produced it. Measured on an Apple M6 laptop, MariaDB 11.8.9 in local Docker. Prototype (Wikipedia) results stay in [EVALUATION.md](EVALUATION.md) and `results/runs/`; they are history, not graded numbers.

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

Run `20261129T004004Z-dev`: `make eval-papers CONFIGS=all`. Manifest: `results/litsearch/20261129T004004Z-dev/manifest.json`. 119 dev questions, top 20 stored per question in `runs`. `sql/grade.sql` and `citehop/metrics.py` agree on every number. Weights untuned (a = 0.7, b = 0.2, c = 0.1); HNSW at M=16, default ef_search 20. Latency is the SQL only; embedding the question is not included.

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
