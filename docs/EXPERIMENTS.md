# Experiments

The research question: do citation links find correct papers that keyword and meaning search miss?

## Configurations

Defined in `citehop/paper_search.py` (`CONFIGS`). SQL in `sql/search/`.

| Config | What it adds | Question it answers | SQL |
|---|---|---|---|
| P | prototype S01: keyword 50 + meaning 50, RRF in Python | Where did the prototype stand on the same data? | `keyword.sql`, `vector.sql` |
| A | keyword only (MariaDB full-text) | How far do plain words get us? | `keyword.sql` |
| B | meaning only (HNSW, cosine) | How much better is a small embedding model? | `vector.sql` |
| C | A + B fused with RRF in SQL | Do the two catch different papers? | `fused.sql` |
| D | C + raw 1-hop neighbours | Does blindly adding citations hurt? | `citehop.sql` |
| E | C + weighted 1-hop | The core claim: do weighted citations help? | `citehop.sql` |
| F | E + fame damping, `/ LOG(2 + n_cited_by)` | Does damping help? | `citehop.sql` |
| G | E + shared references | Is bibliographic coupling a useful signal? | `citehop.sql` |
| H | E + cited together | Is co-citation a useful signal? | `citehop.sql` |
| I | E at 2 hops | Is the second hop worth the noise? | `citehop.sql` |
| J | E + popularity term | Should famous papers get a head start? | `citehop.sql` |
| K | E + concept expansion, IDF-weighted, concepts in 2 to 1,000 papers | Do shared methods and datasets help? | `citehop.sql` |
| L | E + author expansion | Do the same authors write the answers? | `citehop.sql` |
| M | keyword only, BM25 in SQL | Is MariaDB full-text the weak link? | `bm25.sql` |
| N | M + B fused with RRF in SQL (the app's default) | Does a real BM25 make fusion pay off? | `fused_bm25.sql` |
| R | N, top 30 rescored by a cross-encoder, blended with N's order | How much does reading the abstract help? | `fused_bm25.sql`, `papers_text.sql`, `citehop/rerank.py` |

M to R were added after M7 and graded on dev only (RESULTS.md, "BM25 and reranking"). The test
split was not run again (rule 12).

Pipeline for D to L: keyword top 100 and meaning top 100, RRF (k = 60), top 10 seeds, citation signals from the seeds, then the rerank `a * meaning + b * graph + c * popularity`, every term scaled to 0..1. Untuned defaults: a = 0.7, b = 0.2, c = 0.1 (J only). M7 tuned them on dev and froze them (D-22).

## Answers from the test run (M7)

Numbers and intervals: [RESULTS.md](RESULTS.md). One run, frozen weights.

| Question | Answer |
|---|---|
| Do citation links find correct papers that the other two miss? | Almost never: 3 papers in G, 1 in K (through a concept), 0 in the rest |
| Do weighted citations beat fusion (E vs C)? | Not shown. Tuning set the graph weight of E to 0 |
| Is any recall gain over C clear? | No. Every interval for a gain includes 0 |
| Is ranking better than C? | Yes on nDCG@10 and MRR for B and D to L. B has no graph, so this is mostly the meaning score |
| Is the second hop or the shared-reference signal worth it? | Not shown. Both cost about 3.3 s at p50 |

## Concept extraction (M6, cards #13.5, #14.5)

| Item | Value |
|---|---|
| Code | `citehop/extract_concepts.py`, `make extract-concepts` |
| Model | local Ollama `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-IQ3_XXS`, temperature 0, seed 0, thinking off (D-19) |
| Input | every paper with an abstract (56,194), HTML-escaped and fenced in `<abstract>`. At most the first 6,000 characters are sent, because one abstract did not fit the 4,096-token context. The cut was added during the run: 27 of the 52 longer abstracts were cut, 25 were sent whole |
| Output | at most 8 lines of `kind` and `span`, split by a pipe, span 1 to 6 words copied from the abstract |
| Quote check | span must occur in the abstract (case-insensitive, spaces collapsed); the stored evidence is the abstract's own text (D-9) |
| Relation | from the kind (D-20) |
| Cache | `data/raw/concepts/<model>/replies.jsonl`, one line per paper; reruns skip cached papers |
| Cost | 0. Time: about 0.35 to 0.55 abstracts per second on this Mac, so 28 to 45 hours |
| Trial, first 20 abstracts | 120 spans kept, 22 rejected as not in the abstract (15 %) before the case-insensitive match; most rejects were paraphrases |

Gold set: waived by Danial (D-21). There are no labelling templates, no agreement score and no pass bar, so extraction precision and recall are not measured. That is a limit of K.

Merges: exact normalized name only. Candidates by name vector (cosine >= 0.95) go to `results/litsearch/concept_merge_candidates.csv`, not applied. The file keeps the best 5,000 pairs, which ends at cosine 0.9855. The top rows are Chinese names that the English model embeds the same. They are not real duplicates.

## Metrics

`citehop/metrics.py` and `sql/grade.sql`, which must agree (the evaluator checks).

| Metric | Over | Definition |
|---|---|---|
| Recall@5 | specific questions | share of gold papers in the top 5 |
| Recall@20 | broad questions | share of gold papers in the top 20 |
| nDCG@10 | all questions | binary gain, `1 / log2(rank + 1)` discount, over the ideal |
| MRR | all questions | `1 / rank` of the first gold paper in the top 20, else 0 |
| found only via graph | all questions | gold papers whose `found_via` has no `kw` and no `vec`; counted from `runs` after the test run (RESULTS.md) |
| latency | per config | p50 and p95 ms of the SQL per question, query embedding excluded |

## Rules

- Tune on dev only. `python -m citehop.evaluate_papers --split test` refuses to run without `--allow-test`, which is used once in M7.
- Significance: paired bootstrap, 10,000 resamples (seed 42), 95 % interval against config C (M7).
- Every run writes `runs` rows and `results/litsearch/<run_id>/manifest.json` (git commit, dirty flag, hardware, timings, Python and SQL grades).

## Published baselines

LitSearch paper, Recall@5 on specific questions:

| System | Recall@5 |
|---|---|
| Google Scholar (80 inline questions only) | 20.5 |
| BM25 | 50.0 |
| E5-large-v2 | 56.2 |
| GritLM-7B | 74.8 |

Expectation from the literature: graph expansion helps weak retrievers and hurts strong ones when unweighted. In LitSearch, one-hop expansion moved GritLM from 73.2 to 70.3.

The prototype experiments S01 to S03 are in [RETRIEVAL.md](history/RETRIEVAL.md), GRAPH_RETRIEVAL.md (removed in M8) and [CHUNKING_EXPERIMENT.md](history/CHUNKING_EXPERIMENT.md).
