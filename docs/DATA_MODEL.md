# CiteHop data model (MariaDB)

The target schema is in two files. Both are safe to rerun.

| File | Make target | Contents |
|---|---|---|
| [`sql/schema.sql`](../sql/schema.sql) | `make schema` | 6 core tables (card #8) and `search_log` (card #34) |
| [`sql/kg_schema.sql`](../sql/kg_schema.sql) | `make kg-schema` | 6 knowledge graph tables, `papers.venue_id` and the `kg_links` view (card #12.5). Run after `make schema` |

The core tables are copied from `CITEHOP_BOOTSTRAP.md` 4.9 and 4.10. `search_log` is not in the bootstrap. M2 added it for handoff row D9.

Databases created before M8 may still hold the retired Wikipedia tables. See [Retired Wikipedia tables](#retired-wikipedia-tables).

## Diagram

```mermaid
erDiagram
    papers ||--o{ citations : "cites (citing_id)"
    papers ||--o{ citations : "cited by (cited_id)"
    papers ||--o| emb_bge_base : "has vector"
    papers ||--o{ qrels : "is answer"
    queries ||--o{ qrels : "has answers"
    queries ||--o{ runs : "graded for"
    papers ||--o{ runs : "returned in"
    venues |o--o{ papers : "publishes"
    papers ||--o{ paper_authors : "written by"
    authors ||--o{ paper_authors : "wrote"
    papers ||--o{ paper_concepts : "mentions"
    concepts ||--o{ paper_concepts : "mentioned in"
    concepts ||--o{ concept_aliases : "known as"
    search_log
```

## Rules this schema follows

- No vector index in either file (rule 10). M3 adds the cosine index on `emb_bge_base.emb` after the bulk load (card #15). Card #15.5 does the same for `concepts.emb`. `tests/test_schema.py` checks that neither table has one.
- No other index is added to a table after its vector index exists. So every B-tree and FULLTEXT index on `emb_bge_base` and `concepts` must be in the schema files.
- Every foreign key points at `papers`, `queries`, `authors`, `venues` or `concepts`. MariaDB creates a B-tree index for each foreign key column that has none. Those indexes are listed below as "implicit".
- Tables with text use `DEFAULT CHARSET=utf8mb4`. On 11.8.9 that resolves to `utf8mb4_uca1400_ai_ci` (case and accent insensitive).

## Core tables (`sql/schema.sql`)

### `papers`
One row per LitSearch paper.

| Column | Type | Notes |
|---|---|---|
| `corpusid` | `BIGINT` PK | LitSearch corpus id |
| `title` | `TEXT NOT NULL` | |
| `abstract` | `TEXT` | |
| `year` | `SMALLINT NULL` | filled from LitSearch or Semantic Scholar (card #12.7) |
| `n_cited_by` | `INT NOT NULL DEFAULT 0` | in-corpus citation count, filled after `citations` loads (card #10) |
| `venue_id` | `INT NULL` | added by `kg_schema.sql` |

| Index | Columns | Why |
|---|---|---|
| `PRIMARY` | `corpusid` | joins from every other table |
| `ft_title_abstract` | FULLTEXT (`title`, `abstract`) | keyword search with `MATCH ... AGAINST` (card #16) |
| `fk_paper_venue` (implicit) | `venue_id` | foreign key to `venues`; venue lookups in `kg_links` |

### `citations`
The citation graph. One row per in-corpus citation.

| Index | Columns | Why |
|---|---|---|
| `PRIMARY` | (`citing_id`, `cited_id`) | outgoing references of a paper; rejects duplicate edges |
| `k_cited` | (`cited_id`, `citing_id`) | incoming citations, so the recursive CTE can walk both directions (card #22) |

Both columns are foreign keys to `papers`.

### `emb_bge_base`
One 768-dim `BAAI/bge-base-en-v1.5` vector per paper. One table per embedding model, so a second model gets its own `emb_<model>` table.

| Column | Type | Notes |
|---|---|---|
| `corpusid` | `BIGINT` PK, FK to `papers` | |
| `emb` | `VECTOR(768) NOT NULL` | `NOT NULL` because a vector index requires it |

| Index | Columns | Why |
|---|---|---|
| `PRIMARY` | `corpusid` | joins back to `papers` |
| `vx_emb` (added in M3, not in the schema) | VECTOR (`emb`) `DISTANCE=cosine` | meaning search (card #17) |

### `queries`
The 597 LitSearch questions.

| Column | Type | Notes |
|---|---|---|
| `query_id` | `INT` PK | |
| `text` | `TEXT NOT NULL` | |
| `kind` | `ENUM('specific','broad')` | specific: Recall@5. broad: Recall@20 |
| `origin` | `ENUM('inline','author')` | how LitSearch built the question |
| `split` | `ENUM('dev','test')` | stratified 20/80, seed 42 (card #12). Never tune on `test` |

### `qrels`
The answer key: which papers answer which question.

| Index | Columns | Why |
|---|---|---|
| `PRIMARY` | (`query_id`, `corpusid`) | answers per question; grading joins on it |
| `fk_qrels_p` (implicit) | `corpusid` | foreign key to `papers` |

### `runs`
Every graded result. One row per (config, question, rank).

| Column | Type | Notes |
|---|---|---|
| `config` | `VARCHAR(8)` | `A` to `L`, plus `P` for the prototype search |
| `query_id`, `rnk` | `INT`, `SMALLINT` | |
| `corpusid` | `BIGINT` | the returned paper |
| `score` | `DOUBLE` | final score of the config |
| `found_via` | `SET('kw','vec','cite','concept','author')` | every path that found the paper |

| Index | Columns | Why |
|---|---|---|
| `PRIMARY` | (`config`, `query_id`, `rnk`) | a config's ranked list per question |
| `fk_runs_q`, `fk_runs_p` (implicit) | `query_id`; `corpusid` | foreign keys |

### `search_log`
Production observability (card #34). Stores a hash of the query, never the raw text.

| Column | Type | Notes |
|---|---|---|
| `log_id` | `BIGINT AUTO_INCREMENT` PK | |
| `ts` | `TIMESTAMP(3)` | default now, millisecond precision |
| `query_hash` | `BINARY(32)` | 32-byte digest of the normalised query. Card #34 picks the hash (a keyed HMAC is safer than plain SHA-256 against guessing) |
| `config` | `VARCHAR(8)` | which config served the request |
| `n_results` | `SMALLINT` | |
| `latency_ms` | `INT` | |

| Index | Columns | Why |
|---|---|---|
| `PRIMARY` | `log_id` | append-only inserts |
| `k_ts` | `ts` | time-window queries and pruning old rows |

### `bm25_postings` and `bm25_meta`

BM25 for keyword search (configs M, N, R). Built by `make load-bm25` from `papers`; nothing
else writes them.

| Column | Type | Notes |
|---|---|---|
| `term` | `VARCHAR(48)` ascii, binary collation | lower-case token from `citehop/bm25.py`; stopwords dropped |
| `corpusid` | `BIGINT` | the paper |
| `w` | `FLOAT` | the full BM25 weight of the term in the paper (k1 = 1.2, b = 0.75; title counted twice) |

Primary key `(term, corpusid)`, so a search reads one key range per query term and sums `w`.
No foreign key: the loader rebuilds the table in `bm25_postings_next` and swaps it in with one
`RENAME TABLE`. `bm25_meta` keeps one row: paper count, term count, average length, k1, b.

## Knowledge graph tables (`sql/kg_schema.sql`)

### `authors` and `paper_authors`
Authors from Semantic Scholar (card #12.7). `paper_authors.position` is the author order.

| Table | Index | Columns | Why |
|---|---|---|---|
| `authors` | `PRIMARY` | `author_id` | |
| `paper_authors` | `PRIMARY` | (`corpusid`, `author_id`) | authors of a paper |
| `paper_authors` | `k_author` | (`author_id`, `corpusid`) | papers of an author (config L, card #23.6) |

### `venues`
| Index | Columns | Why |
|---|---|---|
| `PRIMARY` | `venue_id` (auto-increment) | |
| `name` | `name` UNIQUE | one row per venue name; lets the loader use `INSERT IGNORE` |

`kg_schema.sql` also adds `papers.venue_id` with `ADD COLUMN IF NOT EXISTS` and the foreign key `fk_paper_venue` with `FOREIGN KEY IF NOT EXISTS`. MariaDB 11.8.9 accepts both, and a second run adds nothing (`tests/test_schema.py`).

### `concepts`, `concept_aliases`, `paper_concepts`
LLM-extracted concepts (cards #13.5 to #15.5).

| Table | Column or index | Why |
|---|---|---|
| `concepts` | `kind ENUM('method','task','dataset','metric')`, `df` (papers per concept), `emb VECTOR(768) NOT NULL` | `df` gives the IDF weight in config K. `emb` is for concept merging |
| `concepts` | `uq_kind_name` UNIQUE (`kind`, `name`) | one row per concept; `INSERT IGNORE` is safe |
| `concept_aliases` | `PRIMARY` (`alias`), `fk_alias_concept` (implicit) | map a surface form to one concept |
| `paper_concepts` | `PRIMARY` (`corpusid`, `concept_id`, `relation`) | concepts of a paper |
| `paper_concepts` | `k_concept` (`concept_id`, `corpusid`) | papers of a concept (config K, card #23.5) |
| `paper_concepts` | `evidence TEXT NOT NULL`, `confidence` | the quote from the abstract that supports the link |

The vector index on `concepts.emb` is added after loading (card #15.5), never in the schema.

## View `kg_links (a, b, rel)`

Every link in both directions, as typed string ids: `paper:<corpusid>`, `author:<id>`, `concept:<id>`, `venue:<id>`.

| `rel` | From | To |
|---|---|---|
| `cites` / `cited_by` | paper | paper |
| `wrote` / `written_by` | author / paper | paper / author |
| `proposes`, `uses`, `evaluates_on`, `addresses` | paper and concept, both directions | |
| `published_in` | paper and venue, both directions | |

Use `kg_links` for exploring: the Graph Explorer and ad hoc 2-hop walks. Use the typed tables for search and grading. They use their own indexes, while `kg_links` builds strings and cannot use an index on `a` or `b`.

## Load order

Foreign keys fix the order:

1. `papers` (card #10)
2. `citations`, then update `papers.n_cited_by` (card #10)
3. `emb_bge_base`, then add the cosine vector index (cards #14, #15)
4. `queries`, then `qrels` (card #12)
5. `venues`, `authors`, `paper_authors`, then `papers.venue_id` (card #12.7)
6. `concepts`, `concept_aliases`, `paper_concepts`, then the `concepts.emb` index (cards #13.5 to #15.5)
7. `runs` (card #19), `search_log` (card #34)
8. `bm25_postings`, `bm25_meta` (any time after `papers`; rebuild after the corpus changes)

## Retired Wikipedia tables

`corpus_versions`, `articles`, `article_categories`, `article_links`, `chunks` and
`embedding_configs` held the prototype's 100 Wikipedia articles. M8 removed every piece of code
that read or wrote them and the schema file that created them (`sql/corpus_schema.sql`, in git
history). Existing databases keep the tables and their rows: dropping them needs a human OK
(rule 17, D-33). Nothing in CiteHop reads them, and `kg_links` does not include them.
