A project for area 4, "Vector search and RAG, natively" for the [MariaDB student database projects, 2026-09](https://mariadb.org/bachelor_hackathon_2026-09/).

<h1 align="center">citehop.</h1>

<p align="center">
  <strong>Big questions. Clear connections.</strong><br>
  A scientific paper search engine that lives entirely inside MariaDB.<br>
  Keyword, meaning and citation graph, fused in SQL, graded on 597 real questions.
</p>

<p align="center">
  <a href="https://github.com/danialeyz/citehop/actions/workflows/ci.yml"><img src="https://github.com/danialeyz/citehop/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/MariaDB-11.8.9-8b7cff?style=flat-square&logo=mariadb&logoColor=white" alt="MariaDB 11.8.9">
  <img src="https://img.shields.io/badge/VECTOR(768)-HNSW_cosine-3dd6c6?style=flat-square" alt="VECTOR(768) with HNSW">
  <img src="https://img.shields.io/badge/LitSearch-64,183_papers-ffb547?style=flat-square" alt="LitSearch, 64,183 papers">
  <img src="https://img.shields.io/badge/licence-MIT-232b3f?style=flat-square" alt="MIT licence">
</p>

<p align="center">
  <img src="docs/images/home.png" alt="The CiteHop search page: a large headline, the search box and the six search modes" width="100%">
</p>

<p align="center">
  <a href="#see-it">See it</a> ·
  <a href="#how-a-search-works">How it works</a> ·
  <a href="#what-we-found">Results</a> ·
  <a href="#run-it">Run it</a> ·
  <a href="#documentation">Docs</a>
</p>

---

## Why CiteHop

Most paper search stops at "these words match". CiteHop also asks "what does this paper mean" and
"who does it cite", and then shows you **why** each paper is on the list.

| | |
|---|---|
| **One database** | BM25, `VECTOR(768)` and a knowledge graph all live in MariaDB 11.8.9. No search cluster, no graph database. |
| **Search you can trust** | Every result names how it was found: keyword, meaning, citation, concept or author. Citation hits show the paper that led to them. |
| **A graph you can walk** | Papers, authors, venues and quoted concepts. Recursive CTEs with a depth limit, and the SQL is one click away. |
| **Graded, not guessed** | 597 labelled LitSearch questions. Weights frozen on dev, one run on test, paired bootstrap intervals. |

## See it

### Search that explains itself

Each paper card says how it was found. A citation path tells you which other hit led to it.
Tags are colour coded and come with a plain-language legend.

<p align="center">
  <img src="docs/images/search-results.png" alt="Ranked search results with Meaning and Citation tags and an iris citation path box" width="100%">
</p>

### The knowledge graph

Two hops around one paper: 60 nodes and 72 links, read live from MariaDB through the `kg_links` view.
<b>Iris</b> papers, <b>teal</b> authors, <b>amber</b> concepts.

<p align="center">
  <img src="docs/images/graph.png" alt="A two-hop knowledge graph: paper cards linked to teal author nodes and amber concept nodes" width="100%">
</p>

Pick any two nodes and CiteHop finds the shortest chain between them, at most four links.
The inspector shows the source record for whatever you click.

<p align="center">
  <img src="docs/images/graph-path.png" alt="A highlighted path between two papers, with the inspector showing the selected paper" width="100%">
</p>

### Every number, on the page

The dashboard reads the one test run straight from the saved results. Each value shows its difference
to the fused baseline C with a 95 % interval. <b>Teal</b> means clearly better, <b>red</b> clearly worse.

<p align="center">
  <img src="docs/images/dashboard.png" alt="The dashboard table with Recall@5, Recall@20, nDCG@10, MRR and latency for every config" width="100%">
</p>

### Library and phone

<table>
  <tr>
    <td width="68%"><img src="docs/images/paper.png" alt="A paper page with its abstract, record, venue and authors"></td>
    <td width="32%"><img src="docs/images/mobile.png" alt="Search results on a phone at 390 px"></td>
  </tr>
  <tr>
    <td align="center">Every paper with its abstract, authors, venue, concepts and citations</td>
    <td align="center">Works at 390 px with no sideways scroll</td>
  </tr>
</table>

## How a search works

```text
question ──► BGE vector (once, on the API) ─┐
          └► BM25 top 100 (bm25_postings) ───┤
             ORDER BY VEC_DISTANCE_COSINE    ├─► RRF in SQL ─► config N, the default (13 ms)
             (emb, ?) LIMIT 100 ─────────────┘        │
                                                       ├─► R: cross-encoder rereads the top 30
                                                       │
                                                       └─► E to L: top 10 seeds, recursive CTE
                                     over citations (1 or 2 hops), shared references, cited
                                     together, concepts, authors; rerank a·meaning + b·graph
```

| Tool | How |
|---|---|
| **Keyword** | BM25 stored in MariaDB: one row per term and paper, summed in SQL (FULLTEXT kept as config A) |
| **Meaning** | one `VECTOR(768)` per paper from `BAAI/bge-base-en-v1.5`, HNSW index with `DISTANCE=cosine` |
| **Graph** | citations, authors, venues and quoted concepts, walked with depth-limited recursive CTEs |

All of it is SQL in [`sql/search/`](sql/search/), called from [`citehop/paper_search.py`](citehop/paper_search.py).
Configurations A to L switch the steps on one by one. P is the old prototype recipe on the same
data. [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) lists them.

## What we found

**Faster and sharper search (dev split, 119 questions).** A real BM25 in SQL replaced MariaDB
FULLTEXT as the keyword step, and an optional cross-encoder rereads the top 30.

| Config | Recall@5 specific | Recall@20 broad | nDCG@10 | p50 ms |
|---|---|---|---|---|
| C fused, FULLTEXT (before) | 0.517 | 0.430 | 0.400 | 90 |
| E + citations (old default) | 0.517 | 0.473 | 0.399 | 572 |
| **N fused, BM25 (new default)** | **0.585** | **0.505** | **0.491** | **13** |
| **R + cross-encoder reranker** | **0.710** | **0.505** | **0.525** | **220** on a GPU |

The test split was run once, before these changes (rule 12). Its numbers:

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

## Run it

Needs Docker, [uv](https://docs.astral.sh/uv/), Node 26 and MariaDB Connector/C:

| System | Connector/C |
|---|---|
| macOS | `brew install mariadb-connector-c` |
| Debian or Ubuntu | `sudo apt install build-essential libmariadb-dev` |
| Windows | Use WSL 2 with Ubuntu and follow the Ubuntu line. The Makefile calls `.venv/bin/python`, which a native Windows venv does not have. |

On Linux and WSL, use `DEVICE=cpu`, or `DEVICE=cuda` with an NVIDIA GPU, in the embed step below.

```bash
cp .env.example .env              # then pick your own passwords
make venv venv-ml frontend-install
make db-up check schema kg-schema
make inspect load-corpus load-questions
make embed-papers DEVICE=mps      # about 13 minutes on an Apple laptop; cpu or cuda also work
make load-vectors check-vectors
make load-bm25                    # BM25 postings for keyword search, about 15 seconds
make api                          # terminal 1: FastAPI on :8000 (API docs at /docs)
make frontend                     # terminal 2: Next.js on :3000, open this one
```

Knowledge graph data (authors, venues, concepts) comes from `citehop/enrich_s2.py` and the
concept extraction; see [docs/DATA_MODEL.md](docs/DATA_MODEL.md). `make help` lists every target.

Production (db, api, app, Caddy with HTTPS): `make prod-up`. Backups, the restore drill, the load
test, deploy and roll back are in [docs/RUNBOOK.md](docs/RUNBOOK.md).

The screenshots above come from the running app: `cd frontend && npm run readme-shots`.

## The app

| Page | What it shows |
|---|---|
| Search | ranked papers with found-via tags; Keyword, Meaning, Fused (default), Reranked, CiteHop with citation paths, and more; an optional answer that cites only the top 5 abstracts |
| Library | every paper with its abstract, authors, venue, quoted concepts, references and citing papers |
| Graph | a capped 1 or 2 hop view of `kg_links`: papers, authors, concepts, venues; paths; the SQL it ran |
| Dashboard | live counts, the LitSearch test results for every config, and the prototype runs as history |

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
| [DESIGN_SYSTEM](docs/design/DESIGN_SYSTEM.md) | the three-colour theme and its rules |
| [MIGRATION_AUDIT](docs/MIGRATION_AUDIT.md) | how the Wikipedia prototype became this, phase by phase |
| [history/](docs/history/README.md) | the prototype's documents |

## About

A project for the Databases course at Constructor University, built by Danial and Akshat for area 4,
"Vector search and RAG, natively", of the [MariaDB student projects](https://mariadb.org/bachelor_hackathon_2026-09/).

## Licence

Code: [MIT](LICENSE). Third-party content keeps its own licence:

| Content | Licence |
|---|---|
| LitSearch questions and paper metadata (downloaded, not in git) | see the [dataset card](https://huggingface.co/datasets/princeton-nlp/LitSearch) |
| Author and venue data from the Semantic Scholar API (downloaded, not in git) | [Semantic Scholar API terms](https://www.semanticscholar.org/product/api/license) |
| `BAAI/bge-base-en-v1.5` | MIT |
| Prototype Wikipedia passages in `eval/` and `results/runs/` | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
