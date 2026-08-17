"""Agent tools. Plain Python functions (called directly by the offline planner
and the online LLM tool-loop) plus JSON schemas for Bedrock tool-binding.

propose_reroute is the guarded action: it never touches the fleet directly — it
runs the MILP gate and logs BOTH the proposal and the verdict to episodic
memory. Only an APPROVED reroute changes shipment state.
"""

from __future__ import annotations

from typing import Any

from app.agent.gate import evaluate_reroute
from app.db import run
from app.memory.episodic import log_event
from app.memory.retrieval import recall
from app.memory.tasks import get_task_queue


def recall_incidents(query: str, country: str) -> dict[str, Any]:
    """Recall similar past incidents from semantic memory."""
    hits = recall(query, country, k=5)
    return {
        "hits": [
            {"fact": h.fact, "subject": h.subject, "importance": round(h.importance, 2),
             "distance": round(h.distance, 3), "score": round(h.score, 3)}
            for h in hits
        ]
    }


def get_shipments(country: str, status: str | None = None) -> dict[str, Any]:
    """List shipments for a country, optionally filtered by status."""
    rows = run(
        "SELECT id, origin, destination, status, priority, weight_kg, due_by "
        "FROM shipments WHERE country=%s AND (%s::STRING IS NULL OR status=%s::STRING) "
        "ORDER BY priority, due_by LIMIT 20",
        (country, status, status),
        fetch="all",
    )
    return {"shipments": [
        {"id": str(r["id"]), "destination": r["destination"], "status": r["status"],
         "priority": r["priority"], "weight_kg": r["weight_kg"],
         "due_by": r["due_by"].isoformat() if r["due_by"] else None}
        for r in rows
    ]}


def get_queue(country: str) -> dict[str, Any]:
    """Inspect the dispatch task queue for a country."""
    rows = get_task_queue(country)
    return {"tasks": [
        {"id": str(r["id"]), "kind": r["kind"], "status": r["status"],
         "claimed_by": r["claimed_by"]}
        for r in rows
    ]}


def propose_reroute(shipment_id: str, reason: str, added_hours: float = 3.0,
                    country: str | None = None) -> dict[str, Any]:
    """Propose rerouting a shipment because of a disruption. The MILP gate
    approves or rejects; only an approved reroute is executed."""
    log_event(country or "?", "agent", "reroute_proposed", reason,
              {"shipment_id": shipment_id, "added_hours": added_hours})
    verdict = evaluate_reroute(shipment_id, added_hours=added_hours)
    log_event(country or "?", "gate",
              "reroute_approved" if verdict.approved else "reroute_rejected",
              verdict.reason, {"shipment_id": shipment_id, **verdict.to_dict()})
    if verdict.approved:
        run("UPDATE shipments SET status='routing' WHERE id=%s", (shipment_id,))
    return verdict.to_dict()


# ---- schemas for Bedrock Converse tool-binding (online mode) ----
TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "recall_incidents",
        "description": "Recall similar past logistics incidents from semantic memory.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "what to recall"},
                "country": {"type": "string", "enum": ["GT", "AR", "UY"]},
            },
            "required": ["query", "country"],
        },
    },
    {
        "name": "get_shipments",
        "description": "List shipments for a country (optionally by status).",
        "parameters": {
            "type": "object",
            "properties": {
                "country": {"type": "string", "enum": ["GT", "AR", "UY"]},
                "status": {"type": "string"},
            },
            "required": ["country"],
        },
    },
    {
        "name": "get_queue",
        "description": "Inspect the dispatch task queue for a country.",
        "parameters": {
            "type": "object",
            "properties": {"country": {"type": "string", "enum": ["GT", "AR", "UY"]}},
            "required": ["country"],
        },
    },
    {
        "name": "propose_reroute",
        "description": "Propose rerouting a shipment due to a disruption. Returns the "
                       "MILP gate verdict (approved/rejected).",
        "parameters": {
            "type": "object",
            "properties": {
                "shipment_id": {"type": "string"},
                "reason": {"type": "string"},
                "added_hours": {"type": "number", "description": "extra hours the reroute adds"},
                "country": {"type": "string", "enum": ["GT", "AR", "UY"]},
            },
            "required": ["shipment_id", "reason"],
        },
    },
]

DISPATCH = {
    "recall_incidents": recall_incidents,
    "get_shipments": get_shipments,
    "get_queue": get_queue,
    "propose_reroute": propose_reroute,
}
