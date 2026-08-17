"""The agent recalls memory, routes through the gate, and persists conversation
state in CockroachDB."""

from __future__ import annotations

import time

from app.agent.brain import run_brain
from app.agent.graph import chat, checkpoint_backend
from app.db import run


def test_brain_recalls_and_gates_a_disruption():
    br = run_brain("GT", "Derrumbe en la ruta a Huehuetenango, suma 2 horas")
    assert br.memories_used, "should recall incidents"
    assert br.gate is not None, "a disruption should reach the gate"
    assert any(a["tool"] == "propose_reroute" for a in br.actions)


def test_gate_verdict_is_logged_to_episodic_memory():
    before = run("SELECT count(*) AS n FROM memory_events WHERE event_type LIKE 'reroute%'",
                 fetch="one")["n"]
    run_brain("GT", "Cierre por bloqueo en la ruta a Cobán, suma 2 horas")
    after = run("SELECT count(*) AS n FROM memory_events WHERE event_type LIKE 'reroute%'",
                fetch="one")["n"]
    assert after >= before + 2  # proposal + verdict both logged


def test_conversation_state_persisted_in_cockroachdb():
    assert checkpoint_backend() == "cockroachdb"
    sess = "test-thread-xyz"
    chat(sess, "AR", "hola, ¿qué sabés de la ruta 9?")
    time.sleep(0.3)
    n = run("SELECT count(*) AS n FROM checkpoints WHERE thread_id=%s", (sess,), fetch="one")["n"]
    assert n > 0, "conversation checkpoint should live in CockroachDB"
