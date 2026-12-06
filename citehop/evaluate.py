"""Shared run helpers for evaluations: latency summaries, git state and hardware.

The prototype C08 evaluator over Wikipedia chunks was removed in M8; the LitSearch evaluation
is citehop/evaluate_papers.py. SCHEMA names the saved prototype runs under results/runs/,
which the Dashboard still reads as history (citehop/runs.py).
"""

from __future__ import annotations

import math
import platform
import statistics
import subprocess

SCHEMA = "citehop-eval-v1"


def percentile(values, q):
    """Nearest-rank percentile; None for no samples."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def latency(values):
    values = [v for v in values if v is not None]
    return {"n": len(values), "unit": "ms",
            "median": round(statistics.median(values), 3) if values else None,
            "p95": percentile(values, 95)}


def mean(values):
    return round(statistics.fmean(values), 4) if values else None


def git_state():
    def run(*args):
        out = subprocess.run(["git", *args], capture_output=True, text=True)
        return out.stdout.strip() if out.returncode == 0 else None

    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain")
    return {"commit": commit, "dirty": bool(status) if status is not None else None}


def hardware():
    chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True,
                          text=True).stdout.strip()
    memory = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True,
                            text=True).stdout.strip()
    return {"platform": platform.platform(), "machine": platform.machine(),
            "cpu": chip or None, "memory_bytes": int(memory) if memory.isdigit() else None,
            "database": "MariaDB in local Docker on the same machine"}
