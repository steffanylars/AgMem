"""Write policy — memory formation is a DECISION, not a dump.

Pipeline (Mem0, arXiv:2504.19413):
    extract candidate facts -> for each, decide ADD | UPDATE | NOOP
against the existing active memory. UPDATE never overwrites: it sets invalid_at
on the old row and inserts a new row in ONE serializable transaction — the Zep
bi-temporal model (arXiv:2501.13956) in pure SQL. That preserves point-in-time
reconstruction via AS OF SYSTEM TIME.

Online (OFFLINE_MODE=0) uses one Bedrock/Claude call for extract and one for
decide, temperature 0. Offline uses deterministic heuristics so the whole
pipeline runs and is testable without AWS.
"""

from __future__ import annotations

import re
from typing import Any

from app.bedrock import complete_json, embed
from app.config import settings
from app.db import run, to_vec, transaction
from app.memory.episodic import log_event
from app.memory.models import Fact, WriteResult

# ------------------------------------------------------------------ subject/extract

_SUBJECT_PATTERNS = [
    r"\bruta\s+[\wáéíóúñ0-9-]+(?:\s+a\s+[\wáéíóúñ]+)?",
    r"\bcliente\s+[\wáéíóúñ]+",
    r"\baduana\s+(?:de\s+)?[\wáéíóúñ]+",
    r"\bpaso\s+[\wáéíóúñ]+",
    r"\bpuerto\s+[\wáéíóúñ]+",
    r"\bfrontera\s+(?:de\s+)?[\wáéíóúñ]+",
]
_QUESTION = re.compile(r"[¿?]")


def _norm_subject(subject: str) -> str:
    return re.sub(r"\s+", " ", subject.strip().lower())


def _guess_subject(text: str) -> str:
    low = text.lower()
    for pat in _SUBJECT_PATTERNS:
        m = re.search(pat, low)
        if m:
            return _norm_subject(m.group(0))
    # fallback: first few significant tokens
    toks = re.findall(r"[\wáéíóúñ]+", low)
    return " ".join(toks[:3]) if toks else "general"


def _heuristic_extract(text: str, country: str) -> list[Fact]:
    facts: list[Fact] = []
    for sentence in re.split(r"(?<=[.!?\n])\s+", text.strip()):
        s = sentence.strip()
        if len(s) < 12 or _QUESTION.search(s):
            continue  # skip fragments and questions
        facts.append(Fact(country=country, subject=_guess_subject(s), fact=s, importance=0.5))
    return facts


def extract_facts(text: str, country: str) -> list[Fact]:
    """Extract candidate facts from a conversation turn."""
    if settings.offline_mode:
        return _heuristic_extract(text, country)
    data = complete_json(
        "You extract durable facts about a logistics operation from a message. "
        "Return a JSON list of objects {subject, fact, importance(0-1)}. "
        "Only stable, reusable facts (routes, clients, constraints) — not chit-chat.",
        f"Country: {country}\nMessage: {text}",
    )
    if not isinstance(data, list):
        return _heuristic_extract(text, country)
    out = []
    for d in data:
        if isinstance(d, dict) and d.get("fact"):
            out.append(
                Fact(
                    country=country,
                    subject=_norm_subject(str(d.get("subject") or _guess_subject(d["fact"]))),
                    fact=str(d["fact"]),
                    importance=float(d.get("importance", 0.5)),
                )
            )
    return out


# ------------------------------------------------------------------ decide

def _active_by_subject(country: str, subject: str) -> list[dict[str, Any]]:
    return run(
        "SELECT id, fact FROM semantic_facts "
        "WHERE country = %s AND lower(subject) = %s AND invalid_at IS NULL",
        (country, _norm_subject(subject)),
        fetch="all",
    )


def decide(candidate: Fact) -> tuple[str, str | None]:
    """Return (action, old_id). action in {ADD, UPDATE, NOOP}.

    Heuristic: a new statement about the SAME subject supersedes the old one
    (UPDATE -> bi-temporal invalidation). Identical text -> NOOP. No prior fact
    on the subject -> ADD. This makes contradictions demonstrable & testable.
    """
    existing = _active_by_subject(candidate.country, candidate.subject)
    if not existing:
        return "ADD", None
    cand_norm = candidate.fact.strip().lower()
    for row in existing:
        if row["fact"].strip().lower() == cand_norm:
            return "NOOP", None
    # same subject, different content -> the newer statement wins
    return "UPDATE", str(existing[0]["id"])


# ------------------------------------------------------------------ apply

def apply_fact(candidate: Fact, action: str, old_id: str | None, source_event: str) -> None:
    """Persist a decision. UPDATE = invalidate-old + insert-new atomically."""
    if action == "NOOP":
        return
    vec = to_vec(embed(candidate.fact))

    def _txn(cur):
        if action == "UPDATE" and old_id is not None:
            cur.execute(
                "UPDATE semantic_facts SET invalid_at = now(), expired_at = now() "
                "WHERE id = %s AND invalid_at IS NULL",
                (old_id,),
            )
        cur.execute(
            "INSERT INTO semantic_facts "
            "(country, subject, fact, embedding, source_event, importance) "
            "VALUES (%s,%s,%s,%s::VECTOR,%s,%s)",
            (
                candidate.country,
                candidate.subject,
                candidate.fact,
                vec,
                source_event,
                candidate.importance,
            ),
        )

    transaction(_txn)


# ------------------------------------------------------------------ orchestration

def write_turn(
    session_id: str, country: str, user_msg: str, agent_msg: str | None = None
) -> WriteResult:
    """Form memory from one conversation turn (called fire-and-forget)."""
    result = WriteResult()

    # working memory (self-expires via TTL)
    run(
        "INSERT INTO scratch_memory (session_id, content) VALUES (%s,%s)",
        (session_id, user_msg),
    )
    # episodic log
    ev_id = log_event(country, "user", "message", user_msg, {"session_id": session_id})
    if agent_msg:
        log_event(country, "agent", "message", agent_msg, {"session_id": session_id})

    # semantic formation
    for candidate in extract_facts(user_msg, country):
        action, old_id = decide(candidate)
        apply_fact(candidate, action, old_id, ev_id)
        result.add(action, candidate.fact, subject=candidate.subject, old_id=old_id)
    return result


# ------------------------------------------------------------------ reads (transparency)

def get_active_facts(country: str) -> list[dict[str, Any]]:
    return run(
        "SELECT id, subject, fact, importance, valid_at, created_at, source_event "
        "FROM semantic_facts WHERE country = %s AND invalid_at IS NULL "
        "ORDER BY importance DESC, created_at DESC",
        (country,),
        fetch="all",
    )


def get_fact_timeline(country: str, subject: str) -> list[dict[str, Any]]:
    """Every version of a subject's facts — active and invalidated — for the
    UI validity timeline."""
    return run(
        "SELECT id, fact, importance, valid_at, invalid_at, created_at, expired_at "
        "FROM semantic_facts WHERE country = %s AND lower(subject) = %s "
        "ORDER BY created_at ASC",
        (country, _norm_subject(subject)),
        fetch="all",
    )


def facts_as_of(country: str, when: str) -> list[dict[str, Any]]:
    """Point-in-time audit: what did the agent know at timestamp `when`?
    Uses CockroachDB time-travel (AS OF SYSTEM TIME)."""
    # `when` must be a SQL timestamp/interval literal, e.g. "'2026-08-18 14:00:00'".
    return run(
        f"SELECT subject, fact FROM semantic_facts AS OF SYSTEM TIME {when} "
        "WHERE country = %s AND invalid_at IS NULL ORDER BY subject",
        (country,),
        fetch="all",
    )
