"""Card #12: load the 597 LitSearch questions and their answer key, with a dev/test split.

    python -m citehop.load_questions [--seed 42]

query_id is the 0-based row number in the pinned `query` parquet. kind comes from
`specificity` (1 specific, 0 broad) and origin from `query_set` (inline_* or manual_*); see
data/NOTES.md. The split is 20 % dev / 80 % test inside each (kind, origin) stratum, drawn
with random.Random(seed), so it is the same on every machine. Safe to rerun.
"""

import argparse
import random
from collections import defaultdict

from citehop import litsearch

DEV_SHARE = 0.2
EXPECTED_QUERIES = 597
KIND = {1: "specific", 0: "broad"}
ORIGIN = {"inline_acl": "inline", "inline_nonacl": "inline",
          "manual_acl": "author", "manual_iclr": "author"}
QUERY_SQL = ("INSERT INTO queries (query_id, text, kind, origin, split) VALUES (?, ?, ?, ?, ?) "
             "ON DUPLICATE KEY UPDATE text = VALUES(text), kind = VALUES(kind), "
             "origin = VALUES(origin), split = VALUES(split)")
QREL_SQL = "INSERT IGNORE INTO qrels (query_id, corpusid) VALUES (?, ?)"


def prepare(records):
    """(query rows without split, qrel pairs). Unknown labels raise instead of guessing."""
    queries, qrels = [], []
    for query_id, record in enumerate(records):
        specificity = record[litsearch.QUERY_SPECIFICITY]
        query_set = record[litsearch.QUERY_SET]
        if specificity not in KIND or query_set not in ORIGIN:
            raise ValueError(f"query {query_id}: unknown labels {specificity!r}, {query_set!r}")
        ids = record[litsearch.QUERY_IDS] or []
        if not ids:
            raise ValueError(f"query {query_id} has no answer")
        queries.append((query_id, record[litsearch.QUERY_TEXT].strip(), KIND[specificity],
                        ORIGIN[query_set]))
        qrels.extend((query_id, cid) for cid in dict.fromkeys(ids))
    return queries, qrels


def split(queries, seed=42, share=DEV_SHARE):
    """{query_id: 'dev' | 'test'}, stratified by (kind, origin)."""
    strata = defaultdict(list)
    for query_id, _text, kind, origin in queries:
        strata[(kind, origin)].append(query_id)
    rng, result = random.Random(seed), {}
    for key in sorted(strata):
        ids = sorted(strata[key])
        rng.shuffle(ids)
        n_dev = round(len(ids) * share)
        result.update({qid: "dev" if i < n_dev else "test" for i, qid in enumerate(ids)})
    return result


def main(seed: int = 42):
    from citehop.db import connect

    records = litsearch.read_table("query").to_pylist()
    queries, qrels = prepare(records)
    if len(queries) != EXPECTED_QUERIES:
        raise SystemExit(f"expected {EXPECTED_QUERIES} queries, got {len(queries)}")
    splits = split(queries, seed)
    rows = [(*query, splits[query[0]]) for query in queries]
    with connect(timeout=120) as connection:
        cursor = connection.cursor()
        cursor.executemany(QUERY_SQL, rows)
        cursor.executemany(QREL_SQL, qrels)
        connection.commit()
        cursor.execute("SELECT split, kind, origin, COUNT(*) FROM queries "
                       "GROUP BY split, kind, origin ORDER BY split, kind, origin")
        for row in cursor.fetchall():
            print(*row)
        cursor.execute("SELECT COUNT(*) FROM queries")
        n_queries = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*), SUM(p.corpusid IS NULL) FROM qrels q "
                       "LEFT JOIN papers p ON p.corpusid = q.corpusid")
        n_qrels, missing = cursor.fetchone()
        cursor.close()
    print(f"queries: {n_queries}, qrels: {n_qrels}, qrels without a paper: {int(missing or 0)}")
    if n_queries != EXPECTED_QUERIES or n_qrels != len(qrels) or missing:
        raise SystemExit("question counts do not match the source")
    print("OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    main(parser.parse_args().seed)
