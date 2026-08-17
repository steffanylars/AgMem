"""FastAPI app — the agent's HTTP surface.

Runs locally with uvicorn and on AWS Lambda via Mangum (function URL). Endpoints
expose not just the chat but the MEMORY itself (active facts, provenance,
validity timeline, working memory) — transparency is a judged criterion.
"""

from __future__ import annotations

import pathlib

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from app.agent.graph import chat, checkpoint_backend
from app.config import settings
from app.db import run
from app.memory.write_policy import get_active_facts, get_fact_timeline

app = FastAPI(title="Torre de Control", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_WEB = pathlib.Path(__file__).resolve().parent.parent / "web" / "index.html"


class ChatIn(BaseModel):
    session_id: str = "web"
    country: str = "GT"
    message: str


@app.get("/health")
def health() -> dict:
    try:
        run("SELECT 1", fetch="one")
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False
    return {
        "ok": db_ok,
        "offline_mode": settings.offline_mode,
        "checkpoint_backend": checkpoint_backend(),
    }


@app.post("/chat")
def post_chat(body: ChatIn) -> JSONResponse:
    result = chat(body.session_id, body.country, body.message)
    return JSONResponse(result)


@app.get("/memory/{country}")
def memory(country: str) -> dict:
    """Active semantic facts (with provenance) for the memory inspector."""
    facts = get_active_facts(country.upper())
    return {
        "country": country.upper(),
        "active_facts": [
            {
                "id": str(f["id"]),
                "subject": f["subject"],
                "fact": f["fact"],
                "importance": round(float(f["importance"]), 2),
                "valid_at": f["valid_at"].isoformat() if f["valid_at"] else None,
                "source_event": str(f["source_event"]) if f["source_event"] else None,
            }
            for f in facts
        ],
    }


@app.get("/memory/{country}/timeline")
def timeline(country: str, subject: str) -> dict:
    """Full validity timeline for a subject — active + invalidated versions."""
    rows = get_fact_timeline(country.upper(), subject)
    return {
        "country": country.upper(),
        "subject": subject,
        "timeline": [
            {
                "fact": r["fact"],
                "valid_at": r["valid_at"].isoformat() if r["valid_at"] else None,
                "invalid_at": r["invalid_at"].isoformat() if r["invalid_at"] else None,
                "active": r["invalid_at"] is None,
            }
            for r in rows
        ],
    }


@app.get("/scratch/{session_id}")
def scratch(session_id: str) -> dict:
    """Working memory for a session — visibly empties as row-level TTL fires."""
    rows = run(
        "SELECT content, created_at FROM scratch_memory WHERE session_id=%s "
        "ORDER BY created_at DESC LIMIT 20",
        (session_id,),
        fetch="all",
    )
    return {"session_id": session_id,
            "items": [{"content": r["content"], "created_at": r["created_at"].isoformat()}
                      for r in rows]}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    if _WEB.exists():
        return _WEB.read_text()
    return "<h1>Torre de Control API</h1><p>POST /chat</p>"


# AWS Lambda entrypoint
try:
    from mangum import Mangum

    handler = Mangum(app)
except ImportError:  # pragma: no cover
    handler = None
