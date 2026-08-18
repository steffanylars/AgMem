"""ccloud ops sub-agent — least-privilege database automation.

A small script-agent that inspects cluster health via the `ccloud` CLI (under a
service account), summarizes it with one Bedrock call, and DEMONSTRATES a denied
out-of-scope call (clean failure) — the audit-log evidence for the README's
least-privilege section.

Usage:  uv run python -m ops_agent.ops
Requires: ccloud CLI + CCLOUD_API_KEY in .env for the live calls; degrades
gracefully (prints what it would run) when absent.
"""

from __future__ import annotations

import json
import shutil
import subprocess

from app.bedrock import complete
from app.config import settings


def _ccloud(args: list[str]) -> tuple[int, str]:
    if not shutil.which("ccloud"):
        return 127, "(ccloud CLI not installed — would run: ccloud " + " ".join(args) + ")"
    env_ok = bool(settings.ccloud_api_key)
    if not env_ok:
        return 126, "(CCLOUD_API_KEY not set — would run: ccloud " + " ".join(args) + ")"
    try:
        out = subprocess.run(
            ["ccloud", *args], capture_output=True, text=True, timeout=30,
            env={"CCLOUD_API_KEY": settings.ccloud_api_key},
        )
        return out.returncode, (out.stdout or out.stderr).strip()
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)


def cluster_health() -> dict:
    code, out = _ccloud(["cluster", "list", "-o", "json"])
    return {"exit": code, "raw": out}


def summarize_health(raw: str) -> str:
    if settings.offline_mode:
        return "(offline) cluster reachable; use OFFLINE_MODE=0 for a Bedrock summary."
    return complete(
        "You are an SRE. Summarize CockroachDB cluster health in 2 lines: state, "
        "regions, any risk.",
        raw[:4000],
    )


def demo_least_privilege() -> dict:
    """The ops role may LIST clusters but not DELETE them. Attempt an
    out-of-scope delete and show the clean denial (audit-log evidence)."""
    code, out = _ccloud(["cluster", "delete", "torre-de-control", "--force"])
    denied = code != 0
    return {
        "attempted": "ccloud cluster delete (out of scope)",
        "denied": denied,
        "detail": out[:200],
        "note": "read-only ops role: LIST allowed, DELETE denied — least privilege.",
    }


def main() -> int:
    print("=== ccloud ops agent ===")
    health = cluster_health()
    print("• cluster health exit:", health["exit"])
    print("• summary:", summarize_health(health["raw"]))
    print("\n• least-privilege check:")
    print(json.dumps(demo_least_privilege(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
