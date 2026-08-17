"""Bi-temporal invariant: facts are invalidated, never overwritten, and the
past is reconstructable with AS OF SYSTEM TIME."""

from __future__ import annotations

import time

from app.db import run
from app.memory.episodic import log_event
from app.memory.models import Fact
from app.memory.write_policy import apply_fact, decide, get_fact_timeline


def _active_facts(country, subject):
    return run(
        "SELECT id, fact, invalid_at FROM semantic_facts "
        "WHERE country=%s AND lower(subject)=%s AND invalid_at IS NULL",
        (country, subject.lower()),
        fetch="all",
    )


def test_contradiction_invalidates_not_deletes():
    country, subject = "UY", "ruta test-bitemporal"
    ev = log_event(country, "user", "message", "seed", {})

    # 1) first fact -> ADD
    f1 = Fact(country=country, subject=subject, fact="La ruta test-bitemporal está abierta.")
    action, old = decide(f1)
    assert action == "ADD"
    apply_fact(f1, action, old, ev)

    active = _active_facts(country, subject)
    assert len(active) == 1
    first_id = str(active[0]["id"])

    # capture a point-in-time BEFORE the contradiction
    ts_row = run("SELECT now()::timestamptz AS t", fetch="one")
    before = ts_row["t"]
    time.sleep(0.05)

    # 2) contradicting fact, same subject -> UPDATE (invalidate old, insert new)
    f2 = Fact(country=country, subject=subject, fact="La ruta test-bitemporal está cerrada por obras.")
    action, old = decide(f2)
    assert action == "UPDATE"
    assert old == first_id
    apply_fact(f2, action, old, ev)

    # old row still exists but is now invalidated
    old_row = run(
        "SELECT invalid_at, expired_at FROM semantic_facts WHERE id=%s", (first_id,), fetch="one"
    )
    assert old_row["invalid_at"] is not None
    assert old_row["expired_at"] is not None

    # exactly one active fact, and it's the new content
    active = _active_facts(country, subject)
    assert len(active) == 1
    assert "cerrada" in active[0]["fact"]

    # timeline shows BOTH versions
    timeline = get_fact_timeline(country, subject)
    assert len(timeline) == 2

    # point-in-time reconstruction: before the contradiction, "abierta" was active
    past = run(
        f"SELECT fact FROM semantic_facts AS OF SYSTEM TIME '{before.isoformat()}' "
        "WHERE country=%s AND lower(subject)=%s AND invalid_at IS NULL",
        (country, subject.lower()),
        fetch="all",
    )
    assert len(past) == 1
    assert "abierta" in past[0]["fact"]
