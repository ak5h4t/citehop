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
| K | E + concept expansion | Do shared methods and datasets help? | M6 |
| L | E + author expansion | Do the same authors write the answers? | M6 |

Pipeline for D to J: keyword top 100 and meaning top 100, RRF (k = 60), top 10 seeds, citation signals from the seeds, then the rerank `a * meaning + b * graph + c * popularity`, every term scaled to 0..1. Untuned defaults: a = 0.7, b = 0.2, c = 0.1 (J only). M7 tunes them on dev.

## Concept extraction (M6, cards #13.5, #14.5)

| Item | Value |
|---|---|
| Code | `citehop/extract_concepts.py`, `make extract-concepts` |
| Model | local Ollama `hf.co/unsloth/Qwen3.6-35B-A3B-GGUF:UD-IQ3_XXS`, temperature 0, seed 0, thinking off (D-19) |
| Input | every paper with an abstract (56,174 after the 20-paper trial), HTML-escaped and fenced in `<abstract>` |
| Output | at most 8 lines of `kind` and `span`, split by a pipe, span 1 to 6 words copied from the abstract |
| Quote check | span must occur in the abstract (case-insensitive, spaces collapsed); the stored evidence is the abstract's own text (D-9) |
| Relation | from the kind (D-20) |
| Cache | `data/raw/concepts/<model>/replies.jsonl`, one line per paper; reruns skip cached papers |
| Cost | 0. Time: about 0.35 to 0.55 abstracts per second on this Mac, so 28 to 45 hours |
| Trial, first 20 abstracts | 120 spans kept, 22 rejected as not in the abstract (15 %) before the case-insensitive match; most rejects were paraphrases |

Gold set: waived by Danial (D-21). There are no labelling templates, no agreement score and no pass bar, so extraction precision and recall are not measured. That is a limit of K.

Merges: exact normalized name only. Candidates by name vector (cosine >= 0.95) go to `results/litsearch/concept_merge_candidates.csv`, not applied.

## Metrics

`citehop/metrics.py` and `sql/grade.sql`, which must agree (the evaluator checks).

| Metric | Over | Definition |
|---|---|---|
| Recall@5 | specific questions | share of gold papers in the top 5 |
| Recall@20 | broad questions | share of gold papers in the top 20 |
| nDCG@10 | all questions | binary gain, `1 / log2(rank + 1)` discount, over the ideal |
| MRR | all questions | `1 / rank` of the first gold paper in the top 20, else 0 |
| found only via graph | all questions | gold papers with `found_via = 'cite'` only (M7) |
| latency | per config | p50 and p95 ms of the SQL per question, query embedding excluded |

## Rules

- Tune on dev only. `python -m citehop.evaluate_papers --split test` refuses to run without `--allow-test`, which is used once in M7.
- Significance: paired bootstrap, 1,000 resamples, 95 % interval against config C (M7).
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

The prototype experiments S01 to S03 are in [RETRIEVAL.md](RETRIEVAL.md), [GRAPH_RETRIEVAL.md](GRAPH_RETRIEVAL.md) and [CHUNKING_EXPERIMENT.md](CHUNKING_EXPERIMENT.md).
