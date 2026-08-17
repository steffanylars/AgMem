"""Agent memory layer — all reads/writes to memory go through this package.

    working    -> scratch_memory   (TTL decay)      [write_policy.write_turn]
    episodic   -> memory_events     (append-only)    [episodic]
    semantic   -> semantic_facts    (bi-temporal)    [write_policy / retrieval]
"""

from app.memory.episodic import get_recent_events, log_event
from app.memory.models import Fact, MemoryHit, WriteResult
from app.memory.retrieval import recall
from app.memory.write_policy import (
    apply_fact,
    decide,
    extract_facts,
    facts_as_of,
    get_active_facts,
    get_fact_timeline,
    write_turn,
)

__all__ = [
    "Fact",
    "MemoryHit",
    "WriteResult",
    "recall",
    "log_event",
    "get_recent_events",
    "write_turn",
    "extract_facts",
    "decide",
    "apply_fact",
    "get_active_facts",
    "get_fact_timeline",
    "facts_as_of",
]
