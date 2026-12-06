"""Card #37: load test the API against a written budget.

    python scripts/load_test.py [--url http://127.0.0.1:8000] [--users 8] [--seconds 60]

Each simulated user loops over a fixed mix of requests with no think time: 50% paper search
(config E 60%, A 20%, B 20%), 25% paper detail, 15% graph (1 hop), 10% paper list. Questions
come from GET /api/v1/questions (dev split only). The budget (BUDGET below and
docs/RUNBOOK.md) is checked at the end; the run fails if any line is over. Results go to
results/load_test.json. Standard library only, so it runs anywhere the API is reachable.
"""

import argparse
import json
import random
import statistics
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# p95 limits in ms per route group, and the largest share of failed requests.
BUDGET = {"search": 2500, "paper": 300, "graph": 1500, "list": 1000, "error_rate": 0.01}
PAPERS = [9192723, 11816014, 207853300, 189927857, 236771976, 226236740, 174801764, 47018994]


def call(url, method="GET", body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read()
            status = response.status
    except urllib.error.HTTPError as error:
        status = error.code
    except Exception:
        status = 0
    return status, (time.perf_counter() - started) * 1000


def percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def user(base, questions, stop, out, seed):
    rng = random.Random(seed)
    while not stop.is_set():
        roll = rng.random()
        if roll < 0.5:
            config = rng.choices(["E", "A", "B"], [0.6, 0.2, 0.2])[0]
            status, ms = call(base + "/api/v1/papers/search", "POST",
                              {"query": rng.choice(questions), "config": config, "k": 10})
            group = "search"
        elif roll < 0.75:
            status, ms = call(f"{base}/api/v1/paper/{rng.choice(PAPERS)}")
            group = "paper"
        elif roll < 0.9:
            status, ms = call(f"{base}/api/v1/graph/paper:{rng.choice(PAPERS)}?hops=1")
            group = "graph"
        else:
            status, ms = call(f"{base}/api/v1/papers?page={rng.randint(1, 50)}")
            group = "list"
        out.append((group, status, ms))


def main(base, users, seconds):
    status, _ = call(base + "/api/v1/health")
    if status != 200:
        raise SystemExit(f"API not healthy at {base} (HTTP {status})")
    with urllib.request.urlopen(base + "/api/v1/questions?limit=20", timeout=30) as response:
        questions = [q["question"] for q in json.load(response)]
    call(base + "/api/v1/papers/search", "POST", {"query": questions[0], "config": "E"}, 120)
    stop, out = threading.Event(), []
    threads = [threading.Thread(target=user, args=(base, questions, stop, out, i))
               for i in range(users)]
    for t in threads:
        t.start()
    time.sleep(seconds)
    stop.set()
    for t in threads:
        t.join()
    report = {"url": base, "users": users, "seconds": seconds, "requests": len(out),
              "rps": round(len(out) / seconds, 2), "groups": {}, "budget": BUDGET}
    failed = sum(1 for _, status, _ in out if status != 200)
    report["error_rate"] = round(failed / len(out), 4) if out else 1.0
    over = []
    for group in ("search", "paper", "graph", "list"):
        times = [ms for g, status, ms in out if g == group and status == 200]
        row = {"n": sum(1 for g, _, _ in out if g == group),
               "p50_ms": round(statistics.median(times), 1) if times else None,
               "p95_ms": round(percentile(times, 95), 1) if times else None}
        report["groups"][group] = row
        if row["p95_ms"] is None or row["p95_ms"] > BUDGET[group]:
            over.append(f"{group} p95 {row['p95_ms']} ms > {BUDGET[group]} ms")
        print(f"{group:7s} n={row['n']:5d}  p50 {row['p50_ms']} ms  p95 {row['p95_ms']} ms  "
              f"(budget {BUDGET[group]} ms)")
    if report["error_rate"] > BUDGET["error_rate"]:
        over.append(f"error rate {report['error_rate']} > {BUDGET['error_rate']}")
    print(f"{len(out)} requests, {report['rps']} per s, error rate {report['error_rate']}")
    report["within_budget"] = not over
    (ROOT / "results" / "load_test.json").write_text(json.dumps(report, indent=2) + "\n")
    if over:
        raise SystemExit("over budget: " + "; ".join(over))
    print("within budget")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--users", type=int, default=8)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    main(args.url.rstrip("/"), args.users, args.seconds)
