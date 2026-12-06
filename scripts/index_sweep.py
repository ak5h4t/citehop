"""Card #21: exact vs HNSW meaning search over M and mhnsw_ef_search, on dev questions only.

    python scripts/index_sweep.py [--m 6,16,32] [--ef 10,20,40,80,160,320] [--keep-m 16]

For each M the script rebuilds vx_emb (DROP INDEX, then ADD VECTOR INDEX ... DISTANCE=cosine;
the vector index is the only index rebuilt, so rule 9 holds). For each ef_search it runs every
dev question through sql/search/vector.sql at k = 100 (the depth fusion uses) and compares the
ids with sql/search/vector_exact.sql. Recall is |HNSW top k ∩ exact top k| / k, averaged.
The cheapest setting (lowest p50) with recall@100 >= 0.95 is printed. At the end the index is
rebuilt with --keep-m (default 16) so the database is left as load_vectors.py builds it.
Results go to results/litsearch/index_sweep.json.
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from citehop import paper_search  # noqa: E402
from citehop.db import connect  # noqa: E402
from citehop.evaluate import percentile  # noqa: E402
from citehop.load_vectors import INDEX_NAME  # noqa: E402

K = 100
TARGET = 0.95
INDEX_SQL = ("ALTER TABLE emb_bge_base ADD VECTOR INDEX vx_emb (emb) M=%(m)s DISTANCE=cosine")


def rebuild(cursor, m):
    cursor.execute("SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = "
                   "DATABASE() AND TABLE_NAME = 'emb_bge_base' AND INDEX_NAME = ?",
                   (INDEX_NAME,))
    if cursor.fetchone()[0]:
        cursor.execute("ALTER TABLE emb_bge_base DROP INDEX vx_emb")
    started = time.perf_counter()
    cursor.execute(INDEX_SQL, {"m": int(m)})
    return round(time.perf_counter() - started, 1)


def main(ms, efs, keep_m):
    embed = paper_search.default_embed_query()
    rows = []
    with connect(timeout=3600) as conn:
        cur = conn.cursor()
        cur.execute("SELECT query_id, text FROM queries WHERE split = 'dev' ORDER BY query_id")
        questions = cur.fetchall()
        vectors = [embed(text) for _, text in questions]
        exact, exact_ms = [], []
        for vector in vectors:
            started = time.perf_counter()
            hits = paper_search.vector_exact("q", K, connection=conn, query_vector=vector)
            exact_ms.append((time.perf_counter() - started) * 1000)
            exact.append([h.corpusid for h in hits])
        print(f"exact: p50 {statistics.median(exact_ms):.1f} ms, {len(questions)} dev questions")
        for m in ms:
            build = rebuild(cur, m)
            print(f"M={m}: index built in {build} s")
            for ef in efs:
                cur.execute("SET SESSION mhnsw_ef_search = ?", (int(ef),))
                recall10, recall100, timings = [], [], []
                for vector, truth in zip(vectors, exact, strict=True):
                    started = time.perf_counter()
                    hits = paper_search.vector("q", K, connection=conn, query_vector=vector)
                    timings.append((time.perf_counter() - started) * 1000)
                    ids = [h.corpusid for h in hits]
                    recall10.append(len(set(ids[:10]) & set(truth[:10])) / 10)
                    recall100.append(len(set(ids) & set(truth)) / K)
                row = {"M": m, "ef_search": ef, "build_seconds": build,
                       "recall_at_10": round(statistics.fmean(recall10), 4),
                       "recall_at_100": round(statistics.fmean(recall100), 4),
                       "p50_ms": round(statistics.median(timings), 2),
                       "p95_ms": round(percentile(timings, 95), 2)}
                rows.append(row)
                print(f"  ef={ef:4d}  R@10 {row['recall_at_10']:.3f}  R@100 "
                      f"{row['recall_at_100']:.3f}  p50 {row['p50_ms']:.1f} ms")
        cur.execute("SET SESSION mhnsw_ef_search = DEFAULT")
        rebuild(cur, keep_m)
    ok = [r for r in rows if r["recall_at_100"] >= TARGET]
    choice = min(ok, key=lambda r: (r["p50_ms"], r["M"], r["ef_search"])) if ok else None
    report = {"k": K, "target_recall": TARGET, "split": "dev", "questions": len(questions),
              "exact_p50_ms": round(statistics.median(exact_ms), 2), "rows": rows,
              "choice": choice, "index_left_with_M": keep_m}
    out = ROOT / "results" / "litsearch" / "index_sweep.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"choice: {choice}")
    print(f"index rebuilt with M={keep_m}; results in {out.relative_to(ROOT)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--m", default="6,16,32")
    parser.add_argument("--ef", default="10,20,40,80,160,320")
    parser.add_argument("--keep-m", type=int, default=16)
    args = parser.parse_args()
    main([int(x) for x in args.m.split(",")], [int(x) for x in args.ef.split(",")],
         args.keep_m)
