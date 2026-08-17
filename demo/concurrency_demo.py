"""Concurrency proof: N workers hammer the dispatch queue; zero double-claims.

CockroachDB's default SERIALIZABLE isolation makes the claim atomic — this is
the exactly-once guarantee that durable-execution frameworks (Temporal, DBOS)
add on top of a database; here the database provides it directly.

Usage:  uv run python -m demo.concurrency_demo [workers]
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from app.memory.tasks import claim_next, pending_count


def run(workers: int = 10) -> dict:
    from db import migrate, seed

    migrate.main()
    seed.main()
    total = pending_count()

    claimed_by: list[tuple[str, str]] = []  # (task_id, worker)

    def worker(i: int) -> list[tuple[str, str]]:
        name = f"worker-{i}"
        mine = []
        while True:
            task = claim_next(worker=name)
            if task is None:
                break
            mine.append((str(task["id"]), name))
        return mine

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(worker, range(workers)):
            claimed_by.extend(res)
    dt = time.perf_counter() - t0

    ids = [tid for tid, _ in claimed_by]
    dupes = [tid for tid, c in Counter(ids).items() if c > 1]
    per_worker = Counter(w for _, w in claimed_by)
    return {
        "workers": workers,
        "tasks": total,
        "claimed": len(ids),
        "unique": len(set(ids)),
        "double_claims": len(dupes),
        "remaining": pending_count(),
        "seconds": dt,
        "throughput": len(ids) / dt if dt else 0.0,
        "per_worker": dict(per_worker),
    }


def main() -> int:
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    r = run(workers)
    print("\n=== Concurrency proof ===")
    print(f"{r['workers']} concurrent workers draining {r['tasks']} tasks")
    print(f"  claimed         : {r['claimed']}")
    print(f"  unique tasks    : {r['unique']}")
    print(f"  DOUBLE-CLAIMS   : {r['double_claims']}   <-- must be 0")
    print(f"  remaining       : {r['remaining']}")
    print(f"  wall time       : {r['seconds']*1000:.0f} ms  ({r['throughput']:.0f} claims/s)")
    print(f"  per worker      : {r['per_worker']}")
    ok = r["double_claims"] == 0 and r["unique"] == r["tasks"] and r["remaining"] == 0
    print("\nRESULT:", "PASS — zero double-claims, queue fully drained" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
