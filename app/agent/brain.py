"""The reasoning core, behind one interface `run_brain`.

Online (OFFLINE_MODE=0): a bounded Bedrock Converse tool-use loop (Claude calls
recall_incidents / propose_reroute / ... until it produces a final answer).

Offline: a deterministic planner that exercises the SAME tools so the entire
demo — recall, gate, bi-temporal writes, region kill — runs without AWS.
Both return an identical BrainResult.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.agent.prompts import SYSTEM
from app.agent.tools import DISPATCH, TOOL_SPECS, propose_reroute, recall_incidents
from app.bedrock import _bedrock_client
from app.config import settings
from app.db import run

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_HOURS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:h\b|horas?|hours?)", re.IGNORECASE)
_DISRUPTION = (
    "derrumbe", "cierre", "cerrad", "bloqueo", "bloque", "inundaci", "aduana",
    "retras", "demora", "paro", "huelga", "piquete", "clima", "temporal",
    "nieve", "reruteo", "rerut", "reroute", "desvío", "desvio", "disrupci",
    "accidente", "manifestaci", "corte",
)
_ES_MARKERS = (" el ", " la ", " qué", "¿", " está", " hay ", " ruta", " envío", " del ")


@dataclass
class BrainResult:
    reply: str
    memories_used: list[dict[str, Any]] = field(default_factory=list)
    gate: dict[str, Any] | None = None
    actions: list[dict[str, Any]] = field(default_factory=list)


def _is_spanish(text: str) -> bool:
    t = f" {text.lower()} "
    return any(m in t for m in _ES_MARKERS) or not text.isascii()


def _extract_added_hours(text: str) -> float:
    m = _HOURS.search(text)
    return float(m.group(1)) if m else 3.0


def _resolve_shipment(country: str, message: str) -> tuple[str | None, str | None]:
    m = _UUID.search(message)
    if m:
        return m.group(0), None
    rows = run(
        "SELECT id, destination FROM shipments WHERE country=%s "
        "AND status IN ('pending','claimed','routing') ORDER BY priority, due_by",
        (country,),
        fetch="all",
    )
    low = message.lower()
    for r in rows:
        if r["destination"] and r["destination"].lower() in low:
            return str(r["id"]), r["destination"]
    if rows:
        return str(rows[0]["id"]), rows[0]["destination"]
    return None, None


# --------------------------------------------------------------------- offline

def _run_offline(country: str, message: str) -> BrainResult:
    result = BrainResult(reply="")
    es = _is_spanish(message)

    rec = recall_incidents(message, country)
    result.memories_used = rec["hits"]
    result.actions.append({"tool": "recall_incidents", "args": {"query": message, "country": country}})

    disruption = any(k in message.lower() for k in _DISRUPTION)
    top = rec["hits"][0] if rec["hits"] else None

    if disruption:
        sid, dest = _resolve_shipment(country, message)
        if sid:
            added = _extract_added_hours(message)
            verdict = propose_reroute(sid, message, added_hours=added, country=country)
            result.gate = verdict
            result.actions.append(
                {"tool": "propose_reroute",
                 "args": {"shipment_id": sid, "added_hours": added, "country": country}}
            )
            memcite = f' Según memoria: "{top["fact"]}".' if top else ""
            if verdict["approved"]:
                where = dest or "el envío"
                result.reply = (
                    (f"Detecté una disrupción. Reruteé {where} — el gate MILP lo APROBÓ "
                     f"(costo {verdict['cost']}, {verdict['details'].get('vehicles_used')} vehículos, "
                     f"{verdict['details'].get('shipments_served')} envíos reasignados).{memcite}")
                    if es else
                    (f"Disruption detected. Rerouted {where} — the MILP gate APPROVED it "
                     f"(cost {verdict['cost']}, {verdict['details'].get('vehicles_used')} vehicles, "
                     f"{verdict['details'].get('shipments_served')} shipments reassigned).{memcite}")
                )
            else:
                result.reply = (
                    (f"Propuse un reruteo pero el gate MILP lo RECHAZÓ: {verdict['reason']} "
                     f"(restricción: {verdict['violated']}). Necesito otra alternativa.{memcite}")
                    if es else
                    (f"I proposed a reroute but the MILP gate REJECTED it: {verdict['reason']} "
                     f"(constraint: {verdict['violated']}). I need another option.{memcite}")
                )
            return result

    # no actionable disruption -> answer from memory
    if top:
        result.reply = (
            f'Según la memoria de incidentes: "{top["fact"]}"' if es
            else f'From incident memory: "{top["fact"]}"'
        )
    else:
        result.reply = (
            "No encuentro incidentes relacionados en memoria." if es
            else "I don't find related incidents in memory."
        )
    return result


# ---------------------------------------------------------------------- online

def _run_online(country: str, message: str) -> BrainResult:
    client = _bedrock_client()
    tool_config = {
        "tools": [
            {"toolSpec": {"name": t["name"], "description": t["description"],
                          "inputSchema": {"json": t["parameters"]}}}
            for t in TOOL_SPECS
        ]
    }
    messages = [{"role": "user", "content": [{"text": f"[country={country}] {message}"}]}]
    result = BrainResult(reply="")

    for _ in range(6):  # bounded ReAct loop
        resp = client.converse(
            modelId=settings.bedrock_chat_model,
            system=[{"text": SYSTEM}],
            messages=messages,
            toolConfig=tool_config,
            inferenceConfig={"temperature": 0.0, "maxTokens": 1024},
        )
        out = resp["output"]["message"]
        messages.append(out)
        tool_uses = [c["toolUse"] for c in out["content"] if "toolUse" in c]
        if not tool_uses:
            result.reply = "".join(c.get("text", "") for c in out["content"]).strip()
            return result

        tool_results = []
        for tu in tool_uses:
            name, args = tu["name"], dict(tu["input"])
            args.setdefault("country", country)
            func = DISPATCH[name]
            data = func(**{k: v for k, v in args.items() if k in func.__code__.co_varnames})
            result.actions.append({"tool": name, "args": args})
            if name == "recall_incidents":
                result.memories_used = data.get("hits", [])
            if name == "propose_reroute":
                result.gate = data
            tool_results.append({"toolResult": {"toolUseId": tu["toolUseId"],
                                                "content": [{"json": data}]}})
        messages.append({"role": "user", "content": tool_results})

    result.reply = "".join(
        c.get("text", "") for c in messages[-1].get("content", []) if isinstance(c, dict)
    ) or "(sin respuesta)"
    return result


def run_brain(country: str, message: str) -> BrainResult:
    if settings.offline_mode:
        return _run_offline(country, message)
    try:
        return _run_online(country, message)
    except Exception as exc:  # noqa: BLE001 — never 500 the demo on an LLM hiccup
        res = _run_offline(country, message)
        res.actions.append({"tool": "_fallback", "error": str(exc)})
        return res


def _default(o):
    return str(o)


def brain_result_json(r: BrainResult) -> str:
    return json.dumps(r.__dict__, default=_default, ensure_ascii=False)
