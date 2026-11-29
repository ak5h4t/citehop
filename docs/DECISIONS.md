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

## Open

Filled by the phase that makes them (see MIGRATION_HANDOFF.md section 6 and CITEHOP_BOOTSTRAP.md 5.5):

- a, b, c weights, query prefix, hop count (#25, M7)
- Extraction model (#14.5), concept merge threshold (#15.5), venue name cleaning (#12.7) (M6)
