"""Procedural / task-state memory — the dispatch_tasks claim queue.

CockroachDB's default SERIALIZABLE isolation makes the claim atomic: two
concurrent agents can never double-claim the same task. The claim is a single
compare-and-set UPDATE; a losing concurrent txn hits a serialization error and
is retried (app.db.run) against the next pending row.
"""

from __future__ import annotations

import json
from typing import Any

from app.db import run

# The atomic claim pattern (from the design brief).
_CLAIM_SQL = """
UPDATE dispatch_tasks
   SET status = 'claimed', claimed_by = %s, claimed_at = now()
 WHERE id = (
        SELECT id FROM dispatch_tasks
         WHERE status = 'pending'
           AND (%s::STRING IS NULL OR payload->>'country' = %s::STRING)
         ORDER BY created_at
         LIMIT 1
       )
   AND status = 'pending'
RETURNING id, shipment_id, kind, payload
"""


def pending_count(country: str | None = None) -> int:
    row = run(
        "SELECT count(*) AS n FROM dispatch_tasks "
        "WHERE status='pending' AND (%s::STRING IS NULL OR payload->>'country' = %s::STRING)",
        (country, country),
        fetch="one",
    )
    return int(row["n"])


def claim_next(worker: str, country: str | None = None) -> dict[str, Any] | None:
    """Atomically claim the oldest pending task. Returns the task or None if the
    queue is empty. Retries when a concurrent claim wins the targeted row but
    other pending tasks remain."""
    for _ in range(50):
        row = run(_CLAIM_SQL, (worker, country, country), fetch="one")
        if row is not None:
            return row
        if pending_count(country) == 0:
            return None
        # lost the race for that row but work remains — try the next one
    return None


def complete_task(task_id: str, result: dict[str, Any] | None = None, ok: bool = True) -> None:
    run(
        "UPDATE dispatch_tasks SET status = %s, result = %s WHERE id = %s",
        ("done" if ok else "failed", json.dumps(result or {}), task_id),
    )


def get_task_queue(country: str, limit: int = 20) -> list[dict[str, Any]]:
    return run(
        "SELECT id, kind, status, claimed_by, payload, created_at FROM dispatch_tasks "
        "WHERE (%s::STRING IS NULL OR payload->>'country' = %s::STRING) "
        "ORDER BY created_at DESC LIMIT %s",
        (country, country, limit),
        fetch="all",
    )
