"""Card #19: run search configurations over one LitSearch split, fill `runs`, grade.

    python -m citehop.evaluate_papers --split dev --configs P,A,B,C
    python -m citehop.evaluate_papers --split dev --configs all

The split is a required argument (rule 12). `test` is refused unless --allow-test is given;
the test split is run once, in M7, after every choice is frozen on dev.

For each config: delete its old rows for the split, store the top 20 per question with
found_via, then grade twice, in Python (citehop/metrics.py) and in SQL (sql/grade.sql), and
fail if they disagree. Questions are embedded once and shared by every config. A manifest
with git state, hardware, timings and both sets of numbers goes to
results/litsearch/<run_id>/manifest.json.
"""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from citehop import metrics, paper_search
from citehop.evaluate import git_state, hardware, latency

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "litsearch"
DEPTH = 20  # rows stored per question; Recall@20 is the deepest metric
SCHEMA = "citehop-litsearch-eval-v1"
INSERT_SQL = ("INSERT INTO runs (config, query_id, rnk, corpusid, score, found_via) "
              "VALUES (?, ?, ?, ?, ?, ?)")
DELETE_SQL = ("DELETE r FROM runs r JOIN queries q ON q.query_id = r.query_id "
              "WHERE r.config = ? AND q.split = ?")
GRADE_FIELDS = ("recall_at_5", "recall_at_20", "ndcg_at_10", "mrr")
WARMUP_QUERY = "untimed warm-up query about machine learning"  # same text as the prototype


def load_questions(connection, split):
    if split not in ("dev", "test"):
        raise ValueError("split must be dev or test")
    cursor = connection.cursor()
    cursor.execute("SELECT q.query_id, q.text, q.kind, GROUP_CONCAT(r.corpusid) FROM queries q "
                   "JOIN qrels r ON r.query_id = q.query_id WHERE q.split = ? "
                   "GROUP BY q.query_id, q.text, q.kind ORDER BY q.query_id", (split,))
    rows = [(qid, text, kind, [int(x) for x in gold.split(",")])
            for qid, text, kind, gold in cursor.fetchall()]
    cursor.close()
    return rows


def grade_sql(connection, split):
    from citehop.paper_search import SQL_DIR

    text = (SQL_DIR.parent / "grade.sql").read_text(encoding="utf-8")
    sql = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))
    cursor = connection.cursor(dictionary=True)
    cursor.execute(sql, {"split": split})
    rows = {row["config"]: row for row in cursor.fetchall()}
    cursor.close()
    return rows


def agree(python, sql, tolerance=1e-6):
    for field in GRADE_FIELDS:
        a, b = python[field], sql[field]
        if (a is None) != (b is None) or (a is not None and abs(a - float(b)) > tolerance):
            return False
    return python["queries"] == sql["queries"]


def run(connection, configs, split, embed, log=print, weights_by_config=None):
    """weights_by_config: {config: {"a", "b", "c"}} from the M7 freeze; default weights else.

    Each config gets one untimed warm-up search before its timed questions (the prototype's
    policy), so the first timed question does not pay for a cold cache.
    """
    weights_by_config = weights_by_config or {}
    questions = load_questions(connection, split)
    kinds = {qid: kind for qid, _, kind, _ in questions}
    embed_started = time.perf_counter()
    vectors = {qid: embed(text) for qid, text, _, _ in questions}
    embed_seconds = time.perf_counter() - embed_started
    cursor = connection.cursor()
    report = {}
    warm_vector = embed(WARMUP_QUERY)
    for config in configs:
        weights = weights_by_config.get(config)
        paper_search.run_config(config, WARMUP_QUERY, DEPTH, connection=connection,
                                query_vector=warm_vector, weights=weights)
        timings, results, rows = [], {}, []
        for qid, text, _, gold in questions:
            started = time.perf_counter()
            hits = paper_search.run_config(config, text, DEPTH, connection=connection,
                                           query_vector=vectors[qid], weights=weights)
            timings.append((time.perf_counter() - started) * 1000)
            results[qid] = ([h.corpusid for h in hits], gold)
            rows.extend((config, qid, h.rank, h.corpusid, h.score, ",".join(h.found_via))
                        for h in hits)
        cursor.execute(DELETE_SQL, (config, split))
        cursor.executemany(INSERT_SQL, rows)
        connection.commit()
        python = metrics.summarize(results, kinds)
        report[config] = {"about": paper_search.CONFIGS[config]["about"], "python": python,
                          "weights": weights, "latency_ms": latency(timings)}
        log(f"{config}: R@5 {python['recall_at_5']:.3f}  R@20 {python['recall_at_20']:.3f}  "
            f"nDCG@10 {python['ndcg_at_10']:.3f}  MRR {python['mrr']:.3f}  "
            f"p50 {report[config]['latency_ms']['median']:.0f} ms")
    sql = grade_sql(connection, split)
    for config in configs:
        row = sql[config]
        report[config]["sql"] = {"queries": int(row["queries"]),
                                 **{f: (float(row[f]) if row[f] is not None else None)
                                    for f in GRADE_FIELDS}}
        report[config]["sql_agrees"] = agree(report[config]["python"], report[config]["sql"])
    cursor.close()
    return report, {"questions": len(questions), "embed_seconds": round(embed_seconds, 1)}


def refresh_statistics(connection):
    """Statistics can be wrong after a crash or a bulk load (TRAPS.md); no data changes."""
    cursor = connection.cursor()
    cursor.execute("ANALYZE TABLE papers, emb_bge_base, citations, concepts, "
                   "paper_concepts, paper_authors")
    cursor.fetchall()
    cursor.close()


def main(argv=None, weights_by_config=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", required=True, choices=("dev", "test"))
    parser.add_argument("--configs", default="P,A,B,C",
                        help="comma list or 'all' (A to L and P)")
    parser.add_argument("--allow-test", action="store_true",
                        help="the one frozen test run in M7; never while tuning")
    args = parser.parse_args(argv)
    if args.split == "test" and not args.allow_test:
        raise SystemExit("refusing the test split without --allow-test (rule 12)")
    configs = (list(paper_search.CONFIGS) if args.configs == "all"
               else [c.strip().upper() for c in args.configs.split(",")])
    unknown = set(configs) - set(paper_search.CONFIGS)
    if unknown:
        raise SystemExit(f"unknown configs: {sorted(unknown)}")

    from citehop.db import connect

    started = datetime.now(UTC)
    embed = paper_search.default_embed_query()
    with connect(timeout=3600) as connection:
        refresh_statistics(connection)
        report, info = run(connection, configs, args.split, embed,
                           weights_by_config=weights_by_config)
    run_id = started.strftime("%Y%m%dT%H%M%SZ") + f"-{args.split}"
    manifest = {"schema": SCHEMA, "run_id": run_id, "split": args.split,
                "started_at": started.isoformat(), "git": git_state(), "hardware": hardware(),
                "depth": DEPTH, "weights": paper_search.DEFAULT_WEIGHTS,
                "search": {"depth": paper_search.DEPTH, "rrf_k": paper_search.RRF_K,
                           "n_seeds": paper_search.N_SEEDS,
                           "graph_cap": paper_search.GRAPH_CAP},
                **info, "configs": report}
    out = RESULTS / run_id
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"run {run_id} -> {out.relative_to(ROOT)}/manifest.json")
    bad = [c for c in configs if not report[c]["sql_agrees"]]
    if bad:
        raise SystemExit(f"Python and SQL grades disagree for {bad}")
    print("OK: Python and SQL grades agree")
    return run_id


if __name__ == "__main__":
    main()
