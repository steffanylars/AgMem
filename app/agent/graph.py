"""LangGraph graph. Conversation state (message history) is persisted in
CockroachDB via the official langchain-cockroachdb checkpointer — so the agent's
working memory survives a region failure: the next turn reloads history from the
database. Memory FORMATION (episodic + bi-temporal semantic) runs fire-and-forget
so the response path never blocks.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from app.agent.brain import run_brain
from app.config import settings
from app.memory.write_policy import write_turn

_writer_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="memwrite")
_graph = None
_graph_lock = threading.Lock()
_checkpoint_backend = "unknown"
_checkpoint_cm = None  # keep the context manager alive so its connection stays open


class State(TypedDict):
    messages: Annotated[list, add_messages]
    country: str
    session_id: str
    result: dict[str, Any]


def _dispatch_node(state: State) -> dict[str, Any]:
    last = state["messages"][-1]
    message = last.content if hasattr(last, "content") else str(last)
    br = run_brain(state["country"], message)
    return {
        "messages": [AIMessage(content=br.reply)],
        "result": {
            "reply": br.reply,
            "memories_used": br.memories_used,
            "gate": br.gate,
            "actions": br.actions,
        },
    }


def _make_checkpointer():
    """Prefer the CockroachDB checkpointer (state in the DB). Fall back to an
    in-memory saver only if setup fails, so dev never hard-crashes."""
    global _checkpoint_backend, _checkpoint_cm
    try:
        from langchain_cockroachdb import CockroachDBSaver

        cm = CockroachDBSaver.from_conn_string(settings.cockroach_url)
        _checkpoint_cm = cm  # retain ref: GC of the CM would close the connection
        saver = cm.__enter__()  # kept open for process lifetime
        saver.setup()
        _checkpoint_backend = "cockroachdb"
        return saver
    except Exception as exc:  # noqa: BLE001
        from langgraph.checkpoint.memory import MemorySaver

        print(f"[graph] CockroachDB checkpointer unavailable ({exc}); using MemorySaver")
        _checkpoint_backend = "memory"
        return MemorySaver()


def get_graph():
    global _graph
    if _graph is None:
        with _graph_lock:
            if _graph is None:
                builder = StateGraph(State)
                builder.add_node("dispatch", _dispatch_node)
                builder.add_edge(START, "dispatch")
                builder.add_edge("dispatch", END)
                _graph = builder.compile(checkpointer=_make_checkpointer())
    return _graph


def checkpoint_backend() -> str:
    get_graph()
    return _checkpoint_backend


def chat(session_id: str, country: str, message: str) -> dict[str, Any]:
    """One dispatch turn. Persists conversation state in CockroachDB and forms
    memory in the background."""
    graph = get_graph()
    state = graph.invoke(
        {"messages": [HumanMessage(content=message)], "country": country,
         "session_id": session_id, "result": {}},
        config={"configurable": {"thread_id": session_id}},
    )
    result = state.get("result") or {}
    reply = result.get("reply", "")
    # fire-and-forget memory formation — the response path never blocks on it
    _writer_pool.submit(_safe_write, session_id, country, message, reply)
    result["checkpoint_backend"] = _checkpoint_backend
    return result


def _safe_write(session_id: str, country: str, message: str, reply: str) -> None:
    try:
        write_turn(session_id, country, message, reply)
    except Exception as exc:  # noqa: BLE001
        print(f"[memwrite] failed: {exc}")
