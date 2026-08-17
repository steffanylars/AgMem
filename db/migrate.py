"""Apply db/schema.sql to the cluster pointed to by COCKROACH_URL.

Usage:
    uv run python -m db.migrate
"""

from __future__ import annotations

import pathlib
import sys

from app.db import connection, executescript

SCHEMA = pathlib.Path(__file__).with_name("schema.sql")


def enable_vector_feature() -> None:
    """Enable vector indexes on older clusters. GA & default-on recently, so
    we try and ignore any failure (Serverless may also restrict this)."""
    try:
        with connection() as conn:
            conn.autocommit = True  # SET CLUSTER SETTING can't run in a txn
            with conn.cursor() as cur:
                cur.execute("SET CLUSTER SETTING feature.vector_index.enabled = true;")
        print("• vector index feature ensured")
    except Exception as exc:  # noqa: BLE001
        print(f"• could not set vector feature flag (ok if already GA): {exc}")


def main() -> int:
    enable_vector_feature()
    sql = SCHEMA.read_text()
    executescript(sql)
    print(f"• applied {SCHEMA.name}")
    # quick sanity: list our tables
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM [SHOW TABLES] ORDER BY table_name;"
        )
        tables = [r["table_name"] for r in cur.fetchall()]
    print("• tables:", ", ".join(tables))
    expected = {
        "shipments",
        "dispatch_tasks",
        "memory_events",
        "semantic_facts",
        "scratch_memory",
        "vehicles",
    }
    missing = expected - set(tables)
    if missing:
        print("! missing tables:", missing)
        return 1
    print("migrate: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
