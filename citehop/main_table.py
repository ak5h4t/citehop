"""Read the M7 test-split results (results/main_table.csv) for the Dashboard.

    results/litsearch/m7/test_run.json          the one test run: run_id, done
    results/litsearch/<run_id>/manifest.json    question counts and when it ran
    results/main_table.csv                      one row per config, written by `make main-table`

Read-only. Nothing here runs a search or reads the test questions. A missing or unfinished run
raises NoResults; a file that does not match the layout raises MalformedResults.
"""

from __future__ import annotations

import csv
import json
import math
import os
from pathlib import Path

METRICS = ("recall_at_5", "recall_at_20", "ndcg_at_10", "mrr")
BASELINE = "C"


class NoResults(LookupError):
    pass


class MalformedResults(ValueError):
    """The saved files exist but do not match the layout (message is path-free)."""


def results_dir() -> Path:
    configured = os.getenv("CITEHOP_RESULTS_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[1] / "results"


def _number(row: dict, key: str) -> float:
    try:
        value = float(row[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise MalformedResults(f"main_table.csv column {key} is missing or not a number") from exc
    if not math.isfinite(value):
        raise MalformedResults(f"main_table.csv column {key} is not finite")
    return value


def _json_object(text: str, what: str) -> dict:
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise MalformedResults(f"{what} is not valid JSON") from exc
    if not isinstance(value, dict):
        raise MalformedResults(f"{what} is not a JSON object")
    return value


def load(root: Path | None = None) -> dict:
    root = root or results_dir()
    done_path = root / "litsearch" / "m7" / "test_run.json"
    table_path = root / "main_table.csv"
    if not done_path.is_file() or not table_path.is_file():
        raise NoResults("no finished test run")
    done = _json_object(done_path.read_text(), "test_run.json")
    if not done.get("done"):
        raise NoResults("the test run is not finished")
    run_id = done.get("run_id")
    if not isinstance(run_id, str) or not run_id or "/" in run_id or run_id.startswith("."):
        raise MalformedResults("test_run.json has no valid run_id")
    manifest_path = root / "litsearch" / run_id / "manifest.json"
    try:
        manifest_text = manifest_path.read_text()
    except OSError as exc:
        raise MalformedResults("the test run manifest is missing") from exc
    manifest = _json_object(manifest_text, "the test run manifest")
    counts = manifest.get("configs", {})
    counts = counts.get(BASELINE, {}) if isinstance(counts, dict) else {}
    counts = counts.get("python", {}) if isinstance(counts, dict) else {}
    counts = counts if isinstance(counts, dict) else {}

    rows = []
    with open(table_path, newline="") as handle:
        for row in csv.DictReader(handle):
            entry = {"config": row.get("config", ""), "about": row.get("about", ""),
                     "weights": (_json_object(row["weights"], "a main_table.csv weights cell")
                                 if row.get("weights") else None),
                     "p50_ms": _number(row, "p50_ms"), "p95_ms": _number(row, "p95_ms")}
            for metric in METRICS:
                entry[metric] = {
                    "value": _number(row, metric),
                    "vs_baseline": _number(row, f"{metric}_vs_C"),
                    "low": _number(row, f"{metric}_vs_C_low"),
                    "high": _number(row, f"{metric}_vs_C_high"),
                }
            rows.append(entry)
    if not rows:
        raise MalformedResults("main_table.csv has no rows")
    return {"run_id": run_id, "split": manifest.get("split", "test"),
            "finished_at": done.get("finished_at"), "questions": manifest.get("questions"),
            "specific": counts.get("specific"), "broad": counts.get("broad"),
            "baseline": BASELINE, "bootstrap": "paired, 10,000 resamples, seed 42, 95 %",
            "rows": rows}
