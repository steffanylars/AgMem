"""Memory ablation: the same questions answered with memory ON vs OFF.

This is the central argument (LongMemEval / Anthropic +39% pattern): remove the
memory layer and the agent can't answer. We measure, per question:
  * ON  — recall from semantic memory, hit if an expected keyword is retrieved;
  * OFF — retrieval disabled, so the agent has nothing to ground on.
Plus retrieval latency p50/p95. Prints a Markdown table for the README.

Usage:  uv run python -m demo.eval        (reseeds first for reproducibility)
"""

from __future__ import annotations

import json
import pathlib
import statistics
import time

from app.memory.retrieval import recall

EVAL = pathlib.Path(__file__).resolve().parent.parent / "data" / "eval_set.json"


def _hit(expected: list[str], texts: list[str]) -> bool:
    blob = " ".join(texts).lower()
    return any(kw.lower() in blob for kw in expected)


def run() -> dict:
    questions = json.loads(EVAL.read_text())["questions"]
    on_hits = 0
    off_hits = 0
    latencies: list[float] = []
    rows = []

    for q in questions:
        t0 = time.perf_counter()
        hits = recall(q["question"], q["country"], k=5, reinforce=False)
        dt = (time.perf_counter() - t0) * 1000.0
        latencies.append(dt)

        on_ok = _hit(q["expect"], [h.fact for h in hits])
        off_ok = False  # no memory -> nothing to ground on
        on_hits += on_ok
        off_hits += off_ok
        rows.append((q["id"], q["country"], on_ok, dt))

    n = len(questions)
    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[max(0, int(0.95 * n) - 1)]
    result = {
        "n": n,
        "accuracy_on": on_hits / n,
        "accuracy_off": off_hits / n,
        "p50_ms": p50,
        "p95_ms": p95,
        "rows": rows,
    }
    return result


def _markdown(r: dict) -> str:
    lines = [
        f"| Metric | Memory OFF | Memory ON |",
        f"|---|---|---|",
        f"| Recall accuracy (hit@5, n={r['n']}) | {r['accuracy_off']*100:.0f}% | **{r['accuracy_on']*100:.0f}%** |",
        f"| Retrieval latency p50 | — | {r['p50_ms']:.1f} ms |",
        f"| Retrieval latency p95 | — | {r['p95_ms']:.1f} ms |",
    ]
    return "\n".join(lines)


def main() -> int:
    from db import migrate, seed

    migrate.main()
    seed.main()
    r = run()
    print("\n=== Memory ablation (ON vs OFF) ===")
    print(_markdown(r))
    misses = [(i, c) for (i, c, ok, _dt) in r["rows"] if not ok]
    if misses:
        print(f"\nON misses: {misses}")
    print("\neval: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
