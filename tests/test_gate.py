"""The MILP gate approves feasible reroutes and rejects infeasible ones."""

from __future__ import annotations

from app.agent.gate import evaluate_reroute
from app.db import run


def _loose_shipment(country="GT"):
    return run(
        "SELECT id FROM shipments WHERE country=%s ORDER BY due_by DESC LIMIT 1",
        (country,), fetch="one",
    )["id"]


def _tight_shipment(country="GT"):
    return run(
        "SELECT id FROM shipments WHERE country=%s ORDER BY due_by ASC LIMIT 1",
        (country,), fetch="one",
    )["id"]


def test_reasonable_reroute_is_approved():
    v = evaluate_reroute(str(_loose_shipment()), added_hours=2.0)
    assert v.approved
    assert v.cost is not None and v.cost > 0
    assert v.assignment  # a real vehicle assignment
    assert any(a["is_target"] for a in v.assignment)


def test_window_blowing_reroute_is_rejected():
    v = evaluate_reroute(str(_tight_shipment()), added_hours=500.0)
    assert not v.approved
    assert v.violated == "time_window"


def test_unknown_shipment_rejected():
    v = evaluate_reroute("00000000-0000-0000-0000-000000000000", added_hours=1.0)
    assert not v.approved
