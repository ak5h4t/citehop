"""Card #36: golden queries that prove a restored database answers like the live one.

    python scripts/golden.py record [--container ID]   live dev DB -> results/golden.json
    python scripts/golden.py check --container ID      compare a restored server with it

Queries run through the mariadb client inside the container (`docker exec`), so recording
and checking format the answers the same way. They cover row counts, the citation graph, one
stored vector byte for byte, a full-text ranking and an exact (index-free) cosine ranking.
Concept tables are left out while M6 still loads them.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "results" / "golden.json"
# Paper 9192723 in the queries is "Constructing Datasets for Multi-hop Reading
# Comprehension Across Documents".
QUERIES = {
    "counts": "SELECT (SELECT COUNT(*) FROM papers), (SELECT COUNT(*) FROM citations), "
              "(SELECT COUNT(*) FROM emb_bge_base), (SELECT COUNT(*) FROM queries), "
              "(SELECT COUNT(*) FROM qrels), (SELECT SUM(n_cited_by) FROM papers)",
    "authors": "SELECT (SELECT COUNT(*) FROM authors), (SELECT COUNT(*) FROM paper_authors), "
               "(SELECT COUNT(*) FROM venues), (SELECT COUNT(venue_id) FROM papers)",
    "split": "SELECT split, kind, COUNT(*) FROM queries GROUP BY split, kind ORDER BY split, kind",
    "cited_by": "SELECT citing_id FROM citations WHERE cited_id = 9192723 ORDER BY citing_id",
    "vector_md5": "SELECT MD5(emb) FROM emb_bge_base WHERE corpusid = 9192723",
    "keyword_top5": "SELECT corpusid FROM papers WHERE MATCH(title, abstract) AGAINST "
                    "('multi-hop question answering dataset' IN NATURAL LANGUAGE MODE) "
                    "ORDER BY MATCH(title, abstract) AGAINST ('multi-hop question answering "
                    "dataset' IN NATURAL LANGUAGE MODE) DESC, corpusid LIMIT 5",
    "exact_neighbours": "SELECT e.corpusid FROM emb_bge_base e IGNORE INDEX (vx_emb) "
                        "ORDER BY VEC_DISTANCE_COSINE(e.emb, (SELECT emb FROM emb_bge_base "
                        "WHERE corpusid = 9192723)), e.corpusid LIMIT 5",
}


def dev_container():
    out = subprocess.run(["docker", "compose", "--env-file", ".env", "-f",
                          "docker/docker-compose.yml", "ps", "-q", "db"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout.strip()
    if not out:
        raise SystemExit("the dev database container is not running")
    return out


def run(container, password, database, sql):
    result = subprocess.run(["docker", "exec", "-e", f"MYSQL_PWD={password}", container,
                             "mariadb", "-uroot", "-N", "-B", database, "-e", sql],
                            capture_output=True, text=True, timeout=600)
    if result.returncode:
        raise SystemExit(f"query failed: {result.stderr.strip()[:300]}")
    return [line.split("\t") for line in result.stdout.splitlines()]


def answers(container, password, database):
    return {name: run(container, password, database, sql) for name, sql in QUERIES.items()}


def main():
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("record", "check"))
    parser.add_argument("--container")
    parser.add_argument("--password", default=os.getenv("DB_ROOT_PASSWORD", ""))
    parser.add_argument("--database", default=os.getenv("DB_NAME", "citehop"))
    args = parser.parse_args()
    if args.mode == "record":
        got = answers(args.container or dev_container(), args.password, args.database)
        GOLDEN.write_text(json.dumps(got, indent=1) + "\n")
        print(f"recorded {len(got)} golden queries in {GOLDEN.relative_to(ROOT)}")
        return
    if not args.container:
        raise SystemExit("check needs --container")
    expected = json.loads(GOLDEN.read_text())
    got = answers(args.container, args.password, args.database)
    bad = [name for name in expected if got.get(name) != expected[name]]
    for name in expected:
        print(f"{'OK  ' if name not in bad else 'FAIL'} {name}")
    if bad:
        sys.exit(f"{len(bad)} golden queries differ: {', '.join(bad)}")
    print("all golden queries match")


if __name__ == "__main__":
    main()
