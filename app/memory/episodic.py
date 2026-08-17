"""Episodic memory — the append-only event log (memory_events)."""

from __future__ import annotations

import json
from typing import Any

from app.db import run


def log_event(
    country: str,
    actor: str,
    event_type: str,
    content: str,
    meta: dict[str, Any] | None = None,
) -> str:
    """Append one event; returns its id (used as provenance for facts)."""
    row = run(
        "INSERT INTO memory_events (country, actor, event_type, content, meta) "
        "VALUES (%s,%s,%s,%s,%s) RETURNING id",
        (country, actor, event_type, content, json.dumps(meta or {})),
        fetch="one",
    )
    return str(row["id"])


def get_recent_events(country: str, n: int = 10) -> list[dict[str, Any]]:
    return run(
        "SELECT id, actor, event_type, content, meta, occurred_at "
        "FROM memory_events WHERE country = %s ORDER BY occurred_at DESC LIMIT %s",
        (country, n),
        fetch="all",
    )
