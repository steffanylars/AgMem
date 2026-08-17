"""Scripted resilience demo (for the video).

Precondition: the 9-node cluster is up (demo/resilience/start_cluster.sh).
The app connects to an AR survivor node. We:
  1. recall GT memory  (region gt ALIVE)
  2. kill the entire GT region
  3. recall GT memory again on the survivor — full memory, RPO = 0.

Usage:  uv run python -m demo.resilience.run_demo
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import time

# connect to an AR node BEFORE importing the app (settings read env at import)
os.environ["COCKROACH_URL"] = "postgresql://root@localhost:26004/defaultdb?sslmode=disable"
os.environ.setdefault("OFFLINE_MODE", "1")

from app.agent.graph import chat  # noqa: E402
from app.memory.retrieval import recall  # noqa: E402

_HERE = pathlib.Path(__file__).resolve().parent
_QUERY = "¿qué pasó con el derrumbe en la ruta CA-1 cerca de Chimaltenango?"


def _recall_gt() -> list[str]:
    return [h.fact for h in recall(_QUERY, "GT", k=5, reinforce=False)]


def main() -> int:
    print("\n=== 1) region gt ALIVE — app on AR survivor node 26004 ===")
    chat("resilience-video", "GT", _QUERY)
    before = _recall_gt()
    print(f"   GT memories recalled: {len(before)}")
    print(f"   top: {before[0][:72] if before else '—'}")

    print("\n=== 2) killing the GT region (3 nodes) ===")
    subprocess.run(["bash", str(_HERE / "kill_region.sh"), "gt"], check=True)

    print("\n=== 3) region gt DEAD — recall GT memory again on the survivor ===")
    t0 = time.perf_counter()
    after = _recall_gt()
    dt = (time.perf_counter() - t0) * 1000
    r2 = chat("resilience-video", "GT", "recordame otra vez ese incidente de la CA-1")
    print(f"   GT memories recalled AFTER region kill: {len(after)}")
    print(f"   top: {after[0][:72] if after else '—'}")
    print(f"   agent still answers: {bool(r2['reply'])}")
    print(f"   first-turn-after-failover latency: {dt:.0f} ms")

    ok = len(after) == len(before) and len(after) > 0
    print("\nRESULT:", "PASS — memory survived full region loss. RPO = 0."
          if ok else "FAIL — memory degraded after region loss.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
