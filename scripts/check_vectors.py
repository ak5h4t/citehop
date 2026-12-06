"""M3b checks (cards #14, #15) on the loaded LitSearch vectors.

    python scripts/check_vectors.py [--sample 100]

1. emb_bge_base holds one row per paper.
2. citehop/embed.py on CPU reproduces the stored vectors of 5 papers (cosine above 0.999).
3. A paper's own title, embedded as a query, finds it at rank 1 with exact search for at least
   90 % of a sample (titles of 4+ words, under 300 characters). The misses are near-duplicate
   papers, so 100 % is not a fair bar for a meaning model. The same rate through the HNSW index
   is printed next to it; the gap is input for the index sweep (card #21).
4. EXPLAIN of sql/search/vector.sql uses vx_emb.
Exits non-zero when a check fails.
"""

import argparse
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from citehop import litsearch, paper_search  # noqa: E402
from citehop.db import connect  # noqa: E402
from citehop.embed import MAX_INPUT_TOKENS, Embedder  # noqa: E402
from citehop.embed_papers import doc_text, verify  # noqa: E402

SELF_CHECK_MIN = 0.9


def main(sample=100, seed=42):
    ids, vectors = verify()
    row_of = {int(cid): i for i, cid in enumerate(ids)}
    records = litsearch.read_table("corpus_clean", columns=["corpusid", "title", "abstract",
                                                            "full_paper"]).to_pylist()
    rng = random.Random(seed)
    embedder = Embedder()
    failures = []
    with connect(timeout=600) as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM emb_bge_base")
        n = cur.fetchone()[0]
        print(f"rows in emb_bge_base: {n} (papers file: {len(ids)})")
        if n != len(ids):
            failures.append("row count")

        short = [r for r in records if r["title"].strip() and r["abstract"].strip()
                 and embedder.input_length(doc_text(r["title"], r["abstract"])[0])
                 <= MAX_INPUT_TOKENS]
        for r in rng.sample(short, 5):
            text, _ = doc_text(r["title"], r["abstract"], r["full_paper"])
            local = np.asarray(embedder.embed([text])[0], dtype="<f4")
            cos = float(local @ vectors[row_of[r["corpusid"]]])
            print(f"local vs stored, paper {r['corpusid']}: cosine {cos:.6f}")
            if cos <= 0.999:
                failures.append(f"vector mismatch {r['corpusid']}")

        titled = [r for r in records if len(r["title"].split()) >= 4 and len(r["title"]) < 300]
        hits = indexed = 0
        for r in rng.sample(titled, sample):
            qv = embedder.embed_query(r["title"])
            ranks = []
            for search in (paper_search.vector_exact, paper_search.vector):
                top = search(r["title"], 5, connection=conn, query_vector=qv)
                ranks.append(next((h.rank for h in top if h.corpusid == r["corpusid"]), None))
            hits += ranks[0] == 1
            indexed += ranks[1] == 1
            if ranks != [1, 1]:
                print(f"title self-check {r['corpusid']}: exact rank {ranks[0]}, "
                      f"HNSW rank {ranks[1]}")
        print(f"title self-check at rank 1: exact {hits}/{sample}, HNSW {indexed}/{sample}")
        if hits < SELF_CHECK_MIN * sample:
            failures.append(f"title self-check {hits}/{sample}")

        plan = paper_search.explain("vector", {"v": vectors[0].tobytes(), "k": 10}, conn)
        keys = [row["key"] for row in plan]
        print(f"EXPLAIN vector.sql keys: {keys}")
        if "vx_emb" not in keys:
            failures.append("vx_emb not used")
    if failures:
        raise SystemExit(f"FAILED: {failures}")
    print("OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sample", type=int, default=100)
    main(parser.parse_args().sample)
