# SQL files

| File | What it does | Card |
|---|---|---|
| `schema.sql` | core LitSearch tables and `search_log` | #8 |
| `kg_schema.sql` | authors, venues, concepts, `kg_links` view | #12.5 |
| `search/keyword.sql` | step 1, MariaDB full-text top k (config A) | #16 |
| `search/vector.sql` | step 2, HNSW meaning top k in the exact index shape (config B) | #17 |
| `search/vector_exact.sql` | step 2 without the index, ground truth for the sweep | #21 |
| `search/fused.sql` | step 3, RRF over steps 1 and 2 (config C) | #18 |
| `search/citehop.sql` | steps 3 to 5: seeds, citation walk, shared references, cited together, rerank (D to J) | #22 to #24 |
| `grade.sql` | Recall@5, Recall@20, nDCG@10, MRR per config from `runs` | #19 |
| `corpus_schema.sql` | legacy Wikipedia prototype tables (until M8) | C03 |
| `search_examples.sql`, `smoke.sql` | legacy prototype examples | C06 |

Parameters use `%(name)s` placeholders and are always bound, never formatted into the text.
