"""The core concurrency guarantee: no task is ever double-claimed."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from app.memory.tasks import claim_next, pending_count


def test_no_double_claim_under_concurrency():
    total = pending_count()
    assert total > 0, "seed should provide pending tasks"

    workers = 12

    def worker(i: int) -> list[str]:
        claimed = []
        while True:
            task = claim_next(worker=f"w{i}")
            if task is None:
                break
            claimed.append(str(task["id"]))
        return claimed

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(worker, range(workers)))

    all_claimed = [tid for r in results for tid in r]
    # every task claimed exactly once — zero duplicates
    assert len(all_claimed) == len(set(all_claimed)), "a task was double-claimed!"
    # and the whole queue was drained
    assert len(set(all_claimed)) == total
    assert pending_count() == 0
