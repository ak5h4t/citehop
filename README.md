<h1 align="center">citehop.</h1>
<p align="center"><strong>Big questions. Clear connections.</strong><br>A scientific paper search engine that runs inside MariaDB.</p>

<p align="center">
  <img src="https://img.shields.io/badge/MariaDB_11.8.9-vectors_+_full--text_+_graph-c6f27b?style=flat-square" alt="MariaDB 11.8.9">
  <img src="https://img.shields.io/badge/LitSearch-64,183_papers-1a1d18?style=flat-square" alt="LitSearch">
  <img src="https://img.shields.io/badge/Next.js-research_workspace-1a1d18?style=flat-square" alt="Next.js">
</p>

CiteHop searches the 64,183 ML and NLP papers of [LitSearch](https://huggingface.co/datasets/princeton-nlp/LitSearch)
with three tools, all in one MariaDB 11.8.9 database:

- **Keyword**: FULLTEXT `MATCH ... AGAINST` on title and abstract.
- **Meaning**: one `VECTOR(768)` per paper from `BAAI/bge-base-en-v1.5`, searched through an HNSW index with `DISTANCE=cosine`.
- **Graph**: citations, authors, venues and quoted concepts, walked with recursive CTEs that have a depth limit.

Every result says how it was found (`kw`, `vec`, `cite`, `concept`, `author`) and, for a citation hit,
which other hit led to it. LitSearch has 597 labelled questions, so every change is graded.

A project for the Databases course at Constructor University, built by Danial and Akshat for area 4,
"Vector search and RAG, natively", of the [MariaDB student projects](https://mariadb.org/bachelor_hackathon_2026-09/).

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/), Node 26 and MariaDB Connector/C (`brew install mariadb-connector-c`).

```bash
cp .env.example .env              # then pick your own passwords
make venv venv-ml frontend-install
make db-up check schema kg-schema
make inspect load-corpus load-questions
make embed-papers DEVICE=mps      # about 13 minutes on an Apple laptop; cpu or cuda also work
make load-vectors check-vectors
make api                          # terminal 1: FastAPI on :8000
make frontend                     # terminal 2: Next.js on :3000
```

Knowledge graph data (authors, venues, concepts) comes from `citehop/enrich_s2.py` and the
concept extraction; see [docs/DATA_MODEL.md](docs/DATA_MODEL.md). `make help` lists every target.

Production (db, api, app, Caddy with HTTPS): `make prod-up`. Backups, the restore drill, the load
test, deploy and roll back are in [docs/RUNBOOK.md](docs/RUNBOOK.md).

## How a search works

```text
question ──► BGE vector (once, on the API) ─┐
          └► MATCH ... AGAINST top 100 ──────┤
             ORDER BY VEC_DISTANCE_COSINE    ├─► RRF in SQL ─► top 10 seeds
             (emb, ?) LIMIT 100 ─────────────┘                    │
                                     recursive CTE over citations (1 or 2 hops, halved per hop)
                                     + shared references, cited together, concepts, authors
                                                                  │
                         rerank: a·meaning + b·graph + c·popularity, each scaled 0 to 1
```

All of it is SQL in [`sql/search/`](sql/search/), called from [`citehop/paper_search.py`](citehop/paper_search.py).
Configurations A to L switch the steps on one by one; P is the old prototype recipe on the same
data. [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) lists them.

## What we found

Test split (478 questions), weights frozen on dev first, one run. Intervals, limits and the dev numbers are in [docs/RESULTS.md](docs/RESULTS.md).

| Config | Recall@5 specific | Recall@20 broad | nDCG@10 | p50 ms |
|---|---|---|---|---|
| P prototype recipe | 0.494 | 0.548 | 0.374 | 78 |
| A keyword | 0.162 | 0.295 | 0.115 | 153 |
| B meaning | 0.535 | 0.592 | 0.437 | 3 |
| C fused | 0.534 | 0.588 | 0.395 | 130 |
| E + citations | 0.544 | 0.600 | 0.444 | 571 |
| K + concepts | 0.551 | 0.638 | 0.452 | 670 |

- No config has a recall gain over C whose 95 % interval excludes 0.
- Ranking (nDCG@10, MRR) is better than C for B and D to L. B has no graph, so most of that is the meaning score.
- Citation links almost never bring in a correct paper that keyword and meaning search both missed: 3 papers in G, 1 in K, 0 in the rest.
- The model checks out: SciFact nDCG@10 is 74.04, the published value. HNSW (M=16) finds 97% of the exact top 100 at about 4 ms instead of 133 ms.

## The app

| Page | What it shows |
|---|---|
| Search | ranked papers with found_via tags and citation paths; an optional answer that cites only the top 5 abstracts |
| Library | every paper with its abstract, authors, venue, quoted concepts, references and citing papers |
| Graph | a capped 1 or 2 hop view of kg_links: papers, authors, concepts, venues; paths; the SQL it ran |
| Dashboard | live counts and the saved prototype evaluation runs |

## Documentation

| Document | Use it for |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | components, data flow, limits, where the code lives |
| [DATA_MODEL](docs/DATA_MODEL.md) | tables, keys, indexes, load order |
| [API](docs/API.md) | routes, errors, the typed client |
| [EXPERIMENTS](docs/EXPERIMENTS.md), [RESULTS](docs/RESULTS.md) | configurations and every number with its command |
| [DECISIONS](docs/DECISIONS.md), [TRAPS](docs/TRAPS.md) | why things are the way they are, and what bit us |
| [RUNBOOK](docs/RUNBOOK.md), [SECURITY](docs/SECURITY.md) | production, backups, deploy, the security checklist |
| [GRAPH_EXPLORER](docs/GRAPH_EXPLORER.md) | the graph view and its bounds |
| [MIGRATION_AUDIT](docs/MIGRATION_AUDIT.md) | how the Wikipedia prototype became this, phase by phase |
| [history/](docs/history/README.md) | the prototype's documents |

## Licence

Code: [MIT](LICENSE). Third-party content keeps its own licence:

| Content | Licence |
|---|---|
| LitSearch questions and paper metadata (downloaded, not in git) | see the [dataset card](https://huggingface.co/datasets/princeton-nlp/LitSearch) |
| Author and venue data from the Semantic Scholar API (downloaded, not in git) | [Semantic Scholar API terms](https://www.semanticscholar.org/product/api/license) |
| `BAAI/bge-base-en-v1.5` | MIT |
| Prototype Wikipedia passages in `eval/` and `results/runs/` | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
