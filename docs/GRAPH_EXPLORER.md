# Graph Explorer

The Graph page (`frontend/app/graph/page.tsx`) is a read-only view of the knowledge graph in
`kg_links`: papers, the papers they cite and that cite them, their authors, their venue and
their quoted concepts. It reads `GET /api/v1/graph/{node}` and `/graph/{node}/path`.

## Opening it

| Link | Seed |
|---|---|
| `/graph?node=paper:9192723` | a paper (also `author:`, `concept:`, `venue:`) |
| Search result "Explore connections" | the paper, with the search hits badged `HIT #n` and a link back |
| Library paper page, author and concept links | the paper, author or concept |

## What it does

| Feature | Detail |
|---|---|
| Canvas | React Flow, deterministic radial layout around the seed; positions never move on expansion |
| Node kinds | paper (card), author (blue), concept (amber), venue (pink); kind filters in the toolbar |
| Edges | citations solid with an arrow at the cited paper; author, concept and venue links dashed |
| Inspector | for a paper: stored abstract, venue, authors and concepts with their quotes; for others: linked papers in view; for an edge: its `kg_links` row |
| Expand | adds the selected node's neighbours around it |
| Path | shortest chain between two nodes, at most 4 links, highlighted on the canvas |
| SQL panel | the one-hop query the API ran, read-only |
| Connection list | the same graph as a keyboard and screen-reader list; the mobile alternative |
| History | Back, Reset and Reset layout |

## Bounds

The API keeps at most 12 edges per node by default (50 at most, most cited neighbour first,
authors in byline order) and 60 nodes per response (200 at most). The browser view holds at
most 200 nodes and 400 edges. When a cap cuts the view, the page says "Showing a limited
neighborhood", and degree counts describe the view only. A link is not evidence that two papers
agree.

Code: `frontend/components/graph/`, `frontend/lib/graph/model.ts` (pure, tested with
`node --test`), `citehop/papers.py`, `sql/graph/`.
