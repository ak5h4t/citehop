"""Live API smoke flow: health -> paper search -> paper -> graph -> path -> stats -> runs.

    python scripts/smoke_api.py [BASE_URL]

BASE_URL defaults to http://127.0.0.1:3000 (the Next.js proxy); pass :8000 to hit FastAPI
directly. Needs the LitSearch data and the embedding model (or CITEHOP_EMBEDDER=fake on the
API). Makes no generator call.
"""

import sys

import httpx

QUESTION = "a dataset for multi-hop question answering"


def main() -> int:
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3000").rstrip("/") + "/api/v1"
    with httpx.Client(timeout=120) as client:
        health = client.get(f"{base}/health").json()
        print("health:", health)
        found = client.post(f"{base}/papers/search", json={"query": QUESTION, "config": "E"})
        found.raise_for_status()
        hits = found.json()["hits"]
        print(f"search: {len(hits)} hits; top: {hits[0]['title'][:70]} via {hits[0]['found_via']}")
        cid = hits[0]["corpusid"]
        paper = client.get(f"{base}/paper/{cid}").json()
        print(f"paper: {paper['venue']}, {len(paper['authors'])} authors, "
              f"{paper['n_cited_by']} cited by, {len(paper['concepts'])} concepts")
        graph = client.get(f"{base}/graph/paper:{cid}", params={"hops": 1}).json()
        print(f"graph: {len(graph['nodes'])} nodes, {len(graph['edges'])} edges, "
              f"truncated={graph['truncated']}")
        target = next((n["id"] for n in graph["nodes"] if n["depth"] == 1), None)
        if target:
            path = client.get(f"{base}/graph/paper:{cid}/path", params={"target": target}).json()
            print(f"path to {target}: found={path['found']}, {len(path['edges'])} links")
        stats = client.get(f"{base}/stats").json()["corpus"]
        print(f"stats: {stats['papers']} papers, {stats['citations']} citations, "
              f"{stats['authors']} authors")
        runs = client.get(f"{base}/runs").json()
        print(f"runs: {len(runs['runs'])} saved prototype runs (history)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
