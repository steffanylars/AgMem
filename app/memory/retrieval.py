"""Semantic recall — vector search (C-SPANN) + Generative-Agents re-ranking.

Retrieval is two stages:
  1. Index-accelerated candidate fetch: the WHERE country=$ ... ORDER BY
     embedding <-> $ LIMIT 20 query is served by the C-SPANN VECTOR INDEX
     (country, embedding) — the country prefix column is why the index applies.
  2. Re-rank the candidates in Python by  recency * importance * relevance
     (Stanford "Generative Agents", arXiv:2304.03442). We do the re-rank in
     Python (not SQL) so the weights are transparent and easy to tune.

On access we optionally reinforce importance (MemoryBank, arXiv:2305.10250):
recalled facts get slightly stronger, mirroring human memory consolidation.
"""

from __future__ import annotations

import math

from app.bedrock import embed
from app.db import run, to_vec
from app.memory.models import MemoryHit

# re-rank weights (documented, tunable)
W_RELEVANCE = 1.0
W_IMPORTANCE = 0.6
W_RECENCY = 0.4
_CANDIDATES = 20


def _recency(age_hours: float, half_life_hours: float = 720.0) -> float:
    """Exponential decay; half-life ~30 days. Recent events score near 1."""
    return math.pow(0.5, max(age_hours, 0.0) / half_life_hours)


def recall(query: str, country: str, k: int = 5, *, reinforce: bool = True) -> list[MemoryHit]:
    vec = to_vec(embed(query))
    rows = run(
        """
        SELECT id, country, subject, fact, importance,
               (embedding <-> %s::VECTOR) AS distance,
               extract(epoch FROM (now() - valid_at)) / 3600.0 AS age_hours
        FROM semantic_facts
        WHERE country = %s AND invalid_at IS NULL
        ORDER BY embedding <-> %s::VECTOR
        LIMIT %s
        """,
        (vec, country, vec, _CANDIDATES),
        fetch="all",
    )

    hits: list[MemoryHit] = []
    for r in rows:
        distance = float(r["distance"])
        relevance = 1.0 / (1.0 + distance)  # smaller L2 -> higher relevance
        recency = _recency(float(r["age_hours"]))
        importance = float(r["importance"])
        score = (
            W_RELEVANCE * relevance
            + W_IMPORTANCE * importance
            + W_RECENCY * recency
        )
        hits.append(
            MemoryHit(
                id=str(r["id"]),
                country=r["country"],
                subject=r["subject"],
                fact=r["fact"],
                importance=importance,
                distance=distance,
                relevance=relevance,
                recency=recency,
                score=score,
            )
        )

    hits.sort(key=lambda h: h.score, reverse=True)
    top = hits[:k]

    if reinforce and top:
        ids = [h.id for h in top]
        run(
            "UPDATE semantic_facts SET importance = least(1.0, importance + 0.02) "
            "WHERE id = ANY(%s::UUID[]) AND invalid_at IS NULL",
            (ids,),
        )
    return top
