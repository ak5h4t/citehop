# LitSearch field notes (card #9)

Recorded from `make inspect` on 2026-11-29. Later loaders read field names from here; the same names are repeated once in `citehop/litsearch.py`.

Source: Hugging Face dataset `princeton-nlp/LitSearch`, pinned to revision `9573fb284a1026c998df47024b888a163f0f0e25`. Every shard is checked against the Hub's SHA-256 before use. Licence: MIT.

| Set | Rows (expected) | Rows (actual) |
|---|---|---|
| query | 597 | 597 |
| corpus_clean | 64,183 | 64,183 |

Files (gitignored), in `data/raw/litsearch/<revision>/`:
- `query/full-00000-of-00001.parquet`
- `corpus_clean/full-0000{0..5}-of-00006.parquet` (1.26 GB, includes full text)
- `s2orc_years.parquet`: `corpusid` and `year` only, read column-wise from `corpus_s2orc` (the 1.6 GB full-text shards are not downloaded)

## corpus_clean fields
| Meaning | Field name | Python type |
|---|---|---|
| paper id (Semantic Scholar corpusid) | `corpusid` | int |
| title | `title` | str (never null; `''` for 6,760 papers) |
| abstract | `abstract` | str (never null; `''` for 7,989 papers) |
| cited ids list | `citations` | list[int] (outgoing, all inside the corpus) |
| full text | `full_paper` | str (used only as the embedding fallback, see below) |
| year (if any) | not in corpus_clean | `corpus_s2orc.year`, float, null for 458 papers, 1952 to 2024 |

Counts:
- 6,197 papers have both an empty title and an empty abstract. 10 of those also have no full text.
- 344,703 citation entries, all to ids inside the corpus, no duplicates inside a list. 100 are self-citations; `load_corpus` drops them, leaving 344,603 rows in `citations`.

## query fields
| Meaning | Field name | Values |
|---|---|---|
| question text | `query` | str, all 597 distinct |
| specific or broad | `specificity` | `1` specific (442), `0` broad (155) |
| inline or author-written | `query_set` | `inline_acl` (98), `inline_nonacl` (253) = inline; `manual_acl` (155), `manual_iclr` (91) = author |
| correct paper ids | `corpusids` | list[int], 1 to 5 ids (563 queries have 1); 639 pairs, all in the corpus |
| quality (not used) | `quality` | `1` (294), `2` (303) |

Mapping used by `load_questions`:
- `query_id` = 0-based row number in the pinned parquet.
- `kind`: `specificity` 1 is `specific`, 0 is `broad`.
- `origin`: `inline_*` is `inline`, `manual_*` is `author`.
- `split`: 20 % dev inside each (kind, origin) stratum, `random.Random(42)`. Result: 119 dev, 478 test.

| split | kind | origin | queries |
|---|---|---|---|
| dev | specific | inline | 46 |
| dev | specific | author | 42 |
| dev | broad | inline | 24 |
| dev | broad | author | 7 |
| test | specific | inline | 185 |
| test | specific | author | 169 |
| test | broad | inline | 96 |
| test | broad | author | 28 |

## Embedding input (card #13)

`citehop/embed_papers.py` builds one input per paper:
- `"{title}\n\n{abstract}"` when both exist, else whichever exists.
- When both are empty (6,197 papers): the first 2,000 characters of `full_paper`. Without this they would all share one identical vector.
- Inputs longer than 512 tokens are truncated at 512 (the model limit). The count is in `manifest.json`.

Vector files, in `data/vectors/bge_base/` (gitignored):

| File | Content |
|---|---|
| `ids.npy` | int64, shape (64183,), corpusid in the row order of `vectors.npy` |
| `vectors.npy` | float32 little-endian, shape (64183, 768), L2-normalised |
| `SHA256SUMS` | `sha256sum -c` format, both files |
| `manifest.json` | model, revision, device, library versions, counts, timing |

Make them with `make embed-papers` (local, free) or `notebooks/embed_colab.ipynb` (free Colab T4). Load them with `make load-vectors`.

## Example rows

query:
```text
{'query_set': 'inline_acl', 'query': 'Are there any research papers on methods to compress large-scale language models using task-agnostic knowledge distillation techniques?', 'specificity': 0, 'quality': 2, 'corpusids': [202719327]}
{'query_set': 'inline_acl', 'query': 'Are there any resources available for translating Tunisian Arabic dialect that contain both manually translated comments by native speakers and additional data ...', 'specificity': 1, 'quality': 2, 'corpusids': [227231792]}
```

corpus_clean (text cut at 160 characters):
```text
{'corpusid': 252715594, 'title': 'PHENAKI: VARIABLE LENGTH VIDEO GENERATION FROM OPEN DOMAIN TEXTUAL DESCRIPTIONS', 'abstract': 'We present Phenaki, a model capable of realistic video synthesis, given a sequence of textual prompts. ...', 'citations': [6628106, 174802916, 238582653], 'full_paper': 'PHENAKI: ...'}
{'corpusid': 13002849, 'title': 'MODE REGULARIZED GENERATIVE ADVERSARIAL NETWORKS', 'abstract': 'Although Generative Adversarial Networks achieve state-of-the-art results ...', 'citations': [], 'full_paper': 'MODE REGULARIZED ...'}
```
