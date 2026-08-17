"""The deterministic MILP gate.

The LLM PROPOSES a reroute; this optimizer APPROVES or REJECTS it. The agent can
only execute an APPROVED reroute — the model never acts on the fleet directly.

Model (generalized assignment / bin-packing): assign the country's in-flight
shipments to vehicles, minimizing operating cost, subject to HARD constraints:
  * vehicle capacity           (kg)
  * driver hours               (per vehicle)
  * delivery time windows      (each shipment must arrive before due_by)
The proposed reroute adds `added_hours` to the target shipment's service time.
If no feasible assignment exists, the gate REJECTS and names the binding
constraint. Solved with PuLP + CBC (bundled).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pulp

from app.db import run


@dataclass
class Verdict:
    approved: bool
    reason: str
    violated: str | None = None
    cost: float | None = None
    assignment: list[dict[str, Any]] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "approved": self.approved,
            "reason": self.reason,
            "violated": self.violated,
            "cost": self.cost,
            "assignment": self.assignment,
            "details": self.details,
        }


def _base_hours(weight_kg: float) -> float:
    """Deterministic service-time estimate for a shipment."""
    return 2.0 + weight_kg / 50.0


def _load_context(country: str) -> tuple[list[dict], list[dict]]:
    shipments = run(
        "SELECT id, destination, weight_kg, priority, "
        "extract(epoch FROM (due_by - now()))/3600.0 AS hours_to_due "
        "FROM shipments WHERE country=%s AND status IN ('pending','claimed','routing') "
        "ORDER BY priority, due_by LIMIT 12",
        (country,),
        fetch="all",
    )
    vehicles = run(
        "SELECT id, plate, capacity_kg, max_hours, hourly_cost FROM vehicles WHERE country=%s",
        (country,),
        fetch="all",
    )
    return shipments, vehicles


def evaluate_reroute(shipment_id: str, added_hours: float = 0.0) -> Verdict:
    """Solve the assignment MILP with the proposed reroute applied to the target
    shipment. Returns APPROVED (with assignment + cost) or REJECTED (+ which
    constraint is binding)."""
    row = run(
        "SELECT id, country, destination, weight_kg, "
        "extract(epoch FROM (due_by - now()))/3600.0 AS hours_to_due "
        "FROM shipments WHERE id=%s",
        (shipment_id,),
        fetch="one",
    )
    if row is None:
        return Verdict(False, f"shipment {shipment_id} not found", violated="unknown")
    country = row["country"]
    shipments, vehicles = _load_context(country)
    if not any(str(s["id"]) == str(shipment_id) for s in shipments):
        shipments.append(row)
    if not vehicles:
        return Verdict(False, "no vehicles available in region", violated="fleet")

    # per-shipment service time (target gets the reroute penalty)
    time_of: dict[str, float] = {}
    weight_of: dict[str, float] = {}
    due_of: dict[str, float] = {}
    for s in shipments:
        sid = str(s["id"])
        extra = added_hours if sid == str(shipment_id) else 0.0
        time_of[sid] = _base_hours(float(s["weight_kg"])) + extra
        weight_of[sid] = float(s["weight_kg"])
        due_of[sid] = float(s["hours_to_due"]) if s["hours_to_due"] is not None else 1e6

    tid = str(shipment_id)
    sids = list(time_of)
    vids = [str(v["id"]) for v in vehicles]
    cap = {str(v["id"]): float(v["capacity_kg"]) for v in vehicles}
    maxh = {str(v["id"]): float(v["max_hours"]) for v in vehicles}
    cost = {str(v["id"]): float(v["hourly_cost"]) for v in vehicles}

    # Hard feasibility of the TARGET reroute (what the gate actually judges).
    if time_of[tid] > due_of[tid]:
        return Verdict(
            False,
            f"reroute pushes shipment past its delivery window "
            f"({time_of[tid]:.1f}h needed, {due_of[tid]:.1f}h to deadline)",
            violated="time_window",
            details={"needed_h": round(time_of[tid], 2), "window_h": round(due_of[tid], 2)},
        )
    if all(weight_of[tid] > cap[v] for v in vids):
        return Verdict(False, "shipment exceeds every vehicle's capacity",
                       violated="capacity", details={"weight": weight_of[tid]})
    if all(time_of[tid] > maxh[v] for v in vids):
        return Verdict(False, "reroute exceeds available driver hours on every vehicle",
                       violated="driver_hours", details={"needed_h": round(time_of[tid], 2)})

    # MILP (generalized assignment): target MUST be served; other in-flight
    # shipments MAY be co-loaded. Minimize operating cost while packing as many
    # extras as feasible (SERVE_REWARD), respecting capacity / hours / windows.
    SERVE_REWARD = 1000.0
    prob = pulp.LpProblem("reroute", pulp.LpMinimize)
    x = {
        (s, v): pulp.LpVariable(f"x_{i}_{j}", cat="Binary")
        for i, s in enumerate(sids)
        for j, v in enumerate(vids)
        if time_of[s] <= due_of[s] and weight_of[s] <= cap[v]  # prune infeasible pairs
    }
    prob += (
        pulp.lpSum(var * time_of[s] * cost[v] for (s, v), var in x.items())
        - SERVE_REWARD * pulp.lpSum(var for (s, v), var in x.items() if s != tid)
    )
    # target served exactly once
    prob += pulp.lpSum(x[(tid, v)] for v in vids if (tid, v) in x) == 1
    # each other shipment served at most once
    for s in sids:
        if s == tid:
            continue
        prob += pulp.lpSum(x[(s, v)] for v in vids if (s, v) in x) <= 1
    # per-vehicle capacity + driver hours
    for v in vids:
        prob += pulp.lpSum(weight_of[s] * x[(s, v)] for s in sids if (s, v) in x) <= cap[v]
        prob += pulp.lpSum(time_of[s] * x[(s, v)] for s in sids if (s, v) in x) <= maxh[v]

    prob.solve(pulp.PULP_CBC_CMD(msg=0))
    if pulp.LpStatus[prob.status] != "Optimal":
        return Verdict(False, "no feasible assignment for the reroute",
                       violated="infeasible_assignment")

    plate = {str(v["id"]): v["plate"] for v in vehicles}
    assignment = []
    op_cost = 0.0
    for (s, v), var in x.items():
        val = var.value()
        if val and val > 0.5:
            op_cost += time_of[s] * cost[v]
            assignment.append({
                "shipment_id": s,
                "vehicle": plate[v],
                "service_h": round(time_of[s], 2),
                "is_target": s == tid,
            })
    return Verdict(
        True,
        "reroute approved: feasible assignment respects capacity, hours and windows",
        cost=round(op_cost, 2),
        assignment=assignment,
        details={"vehicles_used": len({a["vehicle"] for a in assignment}),
                 "shipments_served": len(assignment), "added_hours": added_hours},
    )
