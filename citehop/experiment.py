"""Cards #25, #26, #27: tune on dev, freeze, run test once, bootstrap against C, latency.

    python -m citehop.experiment tune        # dev only: grid over the rerank weights
    python -m citehop.experiment freeze      # apply RULE; write the decision file
    python -m citehop.experiment test        # the one test run; refuses before freeze or twice
    python -m citehop.experiment table       # bootstrap and results/main_table.csv

Tuning reuses one SQL call per (config, dev question): citehop.sql with a k large enough to
return every candidate, plus its scaled meaning, graph and popularity terms. Those terms do not
depend on the weights, so each grid point is a re-sort in Python with the same formula and the
same tie-break as the SQL (score descending, then corpusid). A check compares the Python
re-sort with the SQL top 20 scores at the default weights before any grid point is scored.

The guard is the S03 one (citehop/chunk_experiment.py): `freeze` refuses once a test run
exists, and `test` refuses before the freeze or a second time.
"""

import argparse
import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path

from citehop import evaluate_papers, metrics, paper_search

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "litsearch" / "m7"
TUNED = ("D", "E", "F", "G", "H", "I", "J", "K", "L")   # configs with a rerank
B_GRID = tuple(round(0.05 * i, 2) for i in range(0, 13))  # 0.00 to 0.60
C_GRID = (0.0, 0.05, 0.1, 0.2)                            # popularity, config J only
ALL_CANDIDATES = 1000                                     # above fused + graph_cap
BOOTSTRAP, SEED = 10_000, 42

# Written before the first tuning run; `freeze` copies it into the decision file.
RULE = ("For each config D to L, on the 119 dev questions only: score every grid point by "
        "J = (Recall@5 on specific + Recall@20 on broad) / 2. a = 1 - b - c. b runs from 0 to "
        "0.60 in steps of 0.05; c is 0 except for config J, where it is one of 0, 0.05, 0.1, "
        "0.2. Pick the highest J. Ties go to the smaller b, then the smaller c (the simpler "
        "model). Configs A, B, C and P have no weights. The test split is not read.")


def objective(summary):
    return (summary["recall_at_5"] + summary["recall_at_20"]) / 2


def rerank(candidates, a, b, c, k=evaluate_papers.DEPTH):
    """candidates: [(corpusid, meaning, graph, popularity)] -> top k ids, as the SQL ranks."""
    scored = sorted(((a * m + b * g + c * p, cid) for cid, m, g, p in candidates),
                    key=lambda t: (-t[0], t[1]))
    return [cid for _, cid in scored[:k]]


def same_scores(pool, a, b, c, sql_scores, tolerance=1e-9):
    """True if the Python top k has the SQL top k scores.

    Scores, not ids: papers with identical vectors (near-duplicate entries) tie, and the vector
    query has no tie-break by rule 8, so which of two tied papers fills the last slot can change
    between calls. The score sequence cannot.
    """
    scores = sorted((a * m + b * g + c * p for _, m, g, p in pool), reverse=True)
    top = scores[:len(sql_scores)]
    return len(top) == len(sql_scores) and all(
        abs(x - y) <= tolerance for x, y in zip(top, sql_scores, strict=True))


def grid(config):
    cs = C_GRID if paper_search.CONFIGS[config].get("prior") else (0.0,)
    return [(round(1 - b - c, 2), b, c) for c in cs for b in B_GRID]


def choose(scored):
    """scored: [((a, b, c), summary)] -> best by RULE."""
    return max(scored, key=lambda item: (round(objective(item[1]), 10), -item[0][1],
                                         -item[0][2]))


def candidates(connection, config, text, vector):
    spec = paper_search.CONFIGS[config]
    options = {key: spec[key] for key in ("signal", "hops", "weighted", "damp") if key in spec}
    params = paper_search.citehop_params(paper_search.to_bytes(vector), ALL_CANDIDATES,
                                         **paper_search.DEFAULT_WEIGHTS, **options,
                                         prior=spec.get("prior", False))
    params["q"] = paper_search.validate(text, evaluate_papers.DEPTH)
    rows = paper_search._rows(connection, "citehop", params)
    return [(row[0], float(row[3]), float(row[4]), float(row[5])) for row in rows]


def tune(root=OUT, configs=TUNED, log=print):
    if (root / "decision.json").exists():
        print("decision is frozen; dev tuning after the freeze would not change it",
              file=sys.stderr)
        return 1
    from citehop.db import connect

    embed = paper_search.default_embed_query()
    path = root / "tuning_dev.json"
    report = (json.loads(path.read_text()) if path.exists()
              else {"rule": RULE, "split": "dev", "configs": {}})
    if report["rule"] != RULE:
        raise SystemExit("tuning_dev.json was made under another rule")
    with connect(timeout=3600) as connection:
        questions = evaluate_papers.load_questions(connection, "dev")
        kinds = {qid: kind for qid, _, kind, _ in questions}
        vectors = {qid: embed(text) for qid, text, _, _ in questions}
        for config in configs:
            pools = {qid: candidates(connection, config, text, vectors[qid])
                     for qid, text, _, _ in questions}
            for qid, text, _, _ in questions[:20]:          # Python re-sort == SQL top 20
                sql = paper_search.run_config(config, text, evaluate_papers.DEPTH,
                                              connection=connection, query_vector=vectors[qid])
                spec = paper_search.CONFIGS[config]
                w = paper_search.DEFAULT_WEIGHTS
                c = w["c"] if spec.get("prior") else 0.0
                if not same_scores(pools[qid], w["a"], w["b"], c, [h.score for h in sql]):
                    raise SystemExit(f"{config} q{qid}: Python re-sort differs from the SQL")
            scored = []
            for weights in grid(config):
                results = {qid: (rerank(pools[qid], *weights), gold)
                           for qid, _, _, gold in questions}
                scored.append((weights, metrics.summarize(results, kinds)))
            best, summary = choose(scored)
            report["configs"][config] = {
                "best": dict(zip("abc", best, strict=True)), "best_objective": objective(summary),
                "best_summary": summary,
                "grid": [{"a": w[0], "b": w[1], "c": w[2], "objective": objective(s),
                          "recall_at_5": s["recall_at_5"], "recall_at_20": s["recall_at_20"]}
                         for w, s in scored]}
            log(f"{config}: a={best[0]} b={best[1]} c={best[2]}  J={objective(summary):.4f}  "
                f"R@5 {summary['recall_at_5']:.3f}  R@20 {summary['recall_at_20']:.3f}")
            root.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, indent=2) + "\n")   # after each config
    return 0


def freeze(root=OUT):
    target = root / "decision.json"
    tuning_path = root / "tuning_dev.json"
    if target.exists():
        print(f"{target} already exists; the decision is frozen", file=sys.stderr)
        return 1
    if (root / "test_run.json").exists():
        print("a test run exists; refusing to freeze after it", file=sys.stderr)
        return 1
    tuning = json.loads(tuning_path.read_text())
    missing = [c for c in TUNED if c not in tuning["configs"]]
    if missing:
        print(f"not tuned yet: {missing}", file=sys.stderr)
        return 1
    weights = {config: entry["best"] for config, entry in tuning["configs"].items()}
    decision = {"cards": ["#25"], "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "rule": RULE, "weights": weights, "test_runs_at_freeze": 0}
    target.write_text(json.dumps(decision, indent=2) + "\n")
    print(json.dumps(weights, indent=2))
    return 0


def test(root=OUT):
    decision_path, done = root / "decision.json", root / "test_run.json"
    if not decision_path.exists():
        print("freeze the weights on dev first", file=sys.stderr)
        return 1
    if done.exists():
        print("the test split was already run once; it is not run again", file=sys.stderr)
        return 1
    weights = json.loads(decision_path.read_text())["weights"]
    # Claim the single run before it starts, so a crash cannot lead to a silent second run.
    done.write_text(json.dumps({"started_at": datetime.now(UTC).isoformat(), "done": False})
                    + "\n")
    run_id = evaluate_papers.main(["--split", "test", "--configs", "all", "--allow-test"],
                                  weights_by_config=weights)
    done.write_text(json.dumps({"run_id": run_id, "done": True,
                                "finished_at": datetime.now(UTC).isoformat()}) + "\n")
    return 0


def per_query(connection, split):
    """{config: {qid: (ranked, gold)}} from the runs table, and {qid: kind}."""
    questions = evaluate_papers.load_questions(connection, split)
    gold = {qid: g for qid, _, _, g in questions}
    kinds = {qid: kind for qid, _, kind, _ in questions}
    cursor = connection.cursor()
    cursor.execute("SELECT r.config, r.query_id, r.corpusid FROM runs r JOIN queries q "
                   "ON q.query_id = r.query_id WHERE q.split = ? ORDER BY r.config, r.query_id, "
                   "r.rnk", (split,))
    ranked = {}
    for config, qid, cid in cursor.fetchall():
        ranked.setdefault(config, {}).setdefault(qid, []).append(cid)
    cursor.close()
    return {config: {qid: (rows.get(qid, []), gold[qid]) for qid in gold}
            for config, rows in ranked.items()}, kinds


def values(results, kinds):
    """Per-question values for the four metrics (None where the metric skips the question)."""
    out = {}
    for qid, (ranked, gold) in results.items():
        out[qid] = {
            "recall_at_5": (metrics.recall_at(ranked, gold, metrics.SPECIFIC_K)
                            if kinds[qid] == "specific" else None),
            "recall_at_20": (metrics.recall_at(ranked, gold, metrics.BROAD_K)
                             if kinds[qid] == "broad" else None),
            "ndcg_at_10": metrics.ndcg_at(ranked, gold), "mrr": metrics.mrr(ranked, gold)}
    return out


def paired_bootstrap(system, baseline, field, n=BOOTSTRAP, seed=SEED):
    """95% interval of mean(system - baseline) over the questions the field covers."""
    qids = sorted(q for q in system if system[q][field] is not None)
    diffs = [system[q][field] - baseline[q][field] for q in qids]
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(n))
    return {"delta": sum(diffs) / len(diffs), "low": means[int(0.025 * n)],
            "high": means[int(0.975 * n) - 1], "n": len(diffs)}


def table(root=OUT):
    import csv

    from citehop.db import connect

    done = root / "test_run.json"
    if not done.exists() or not json.loads(done.read_text()).get("done"):
        print("no finished test run", file=sys.stderr)
        return 1
    run_id = json.loads(done.read_text())["run_id"]
    manifest = json.loads((evaluate_papers.RESULTS / run_id / "manifest.json").read_text())
    weights = json.loads((root / "decision.json").read_text())["weights"]
    with connect(timeout=600) as connection:
        results, kinds = per_query(connection, "test")
    base = values(results["C"], kinds)
    fields = evaluate_papers.GRADE_FIELDS
    rows = []
    for config in paper_search.CONFIGS:
        entry = manifest["configs"][config]
        mine = values(results[config], kinds)
        row = {"config": config, "about": entry["about"],
               "weights": json.dumps(weights.get(config)) if config in weights else ""}
        for field in fields:
            row[field] = round(entry["python"][field], 4)
            if config != "C":
                ci = paired_bootstrap(mine, base, field)
                row[f"{field}_vs_C"] = round(ci["delta"], 4)
                row[f"{field}_vs_C_low"] = round(ci["low"], 4)
                row[f"{field}_vs_C_high"] = round(ci["high"], 4)
            else:
                row[f"{field}_vs_C"] = row[f"{field}_vs_C_low"] = row[f"{field}_vs_C_high"] = 0
        row["p50_ms"] = round(entry["latency_ms"]["median"], 1)
        row["p95_ms"] = round(entry["latency_ms"]["p95"], 1)
        rows.append(row)
    out = ROOT / "results" / "main_table.csv"
    with open(out, "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {out.relative_to(ROOT)} ({len(rows)} configs, test run {run_id})")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("tune", "freeze", "test", "table"))
    parser.add_argument("--configs", default=",".join(TUNED), help="tune only: comma list")
    args = parser.parse_args(argv)
    if args.command == "tune":
        configs = [c.strip().upper() for c in args.configs.split(",")]
        if set(configs) - set(TUNED):
            raise SystemExit(f"tune takes configs from {TUNED}")
        return tune(configs=configs)
    return {"freeze": freeze, "test": test, "table": table}[args.command]()


if __name__ == "__main__":
    sys.exit(main())
