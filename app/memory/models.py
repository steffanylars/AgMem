"""Typed records passed around the memory layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Fact:
    """A candidate or stored semantic fact."""

    country: str
    subject: str
    fact: str
    importance: float = 0.5
    id: str | None = None
    source_event: str | None = None
    valid_at: datetime | None = None
    invalid_at: datetime | None = None
    created_at: datetime | None = None
    expired_at: datetime | None = None


@dataclass
class MemoryHit:
    """A recalled fact plus its scoring breakdown (for transparency)."""

    id: str
    country: str
    subject: str
    fact: str
    importance: float
    distance: float
    relevance: float
    recency: float
    score: float

    def summary(self) -> str:
        return self.fact


@dataclass
class WriteResult:
    """What the write policy did on a turn — surfaced to the UI for transparency."""

    actions: list[dict[str, Any]] = field(default_factory=list)

    def add(self, action: str, fact: str, **extra: Any) -> None:
        self.actions.append({"action": action, "fact": fact, **extra})
