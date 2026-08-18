"""psycopg 3 connection + retry helpers.

Everything talks to CockroachDB through here. We use a small connection pool
(good for warm Lambda reuse) and a retry wrapper for transient errors:
serialization failures (40001) and connection drops. That retry is *why* the
agent survives a region failure — the pool reconnects to a surviving replica
and the statement is retried transparently.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings

# Transient error SQLSTATEs worth retrying.
_RETRY_SQLSTATES = {
    "40001",  # serialization_failure (retry the transaction)
    "40P01",  # deadlock_detected
    "08006",  # connection_failure
    "08003",  # connection_does_not_exist
    "08001",  # sqlclient_unable_to_establish_sqlconnection
    "57P01",  # admin_shutdown (node draining / killed)
}

_pool: ConnectionPool | None = None


def _conninfo() -> str:
    """CockroachDB Cloud presents a publicly-signed (Let's Encrypt) cert that
    isn't always in the OS trust store. When verifying, point sslrootcert at the
    bundled Mozilla CA (certifi) — portable across macOS dev and the Lambda
    container. Leaves local insecure/disabled URLs untouched."""
    url = settings.cockroach_url
    if "sslmode=verify" in url and "sslrootcert" not in url:
        import certifi

        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}sslrootcert={certifi.where()}"
    return url


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            conninfo=_conninfo(),
            min_size=1,
            max_size=8,
            max_idle=30,
            kwargs={"application_name": "torre-de-control", "row_factory": dict_row},
            open=True,
        )
    return _pool


def to_vec(embedding: Sequence[float]) -> str:
    """Format a Python vector as the string literal CockroachDB's VECTOR accepts."""
    return "[" + ",".join(repr(float(x)) for x in embedding) + "]"


def _is_transient(exc: BaseException) -> bool:
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate in _RETRY_SQLSTATES:
        return True
    return isinstance(exc, psycopg.OperationalError)


@contextmanager
def connection():
    """Borrow a pooled connection."""
    pool = get_pool()
    with pool.connection() as conn:
        yield conn


def run(
    sql: str,
    params: Sequence[Any] | None = None,
    *,
    fetch: str | None = None,
    retries: int = 5,
) -> Any:
    """Execute a statement with transparent retry on transient failures.

    fetch: None -> rowcount, "all" -> list[dict], "one" -> dict | None.
    """
    attempt = 0
    while True:
        attempt += 1
        try:
            with connection() as conn, conn.cursor() as cur:
                cur.execute(sql, params)
                if fetch == "all":
                    return cur.fetchall()
                if fetch == "one":
                    return cur.fetchone()
                return cur.rowcount
        except Exception as exc:  # noqa: BLE001 — we classify then re-raise
            if _is_transient(exc) and attempt <= retries:
                # exponential backoff with a small cap; lets a killed region
                # finish failing over before we retry.
                time.sleep(min(0.1 * (2 ** (attempt - 1)), 2.0))
                continue
            raise


def transaction(func, *, retries: int = 5):
    """Run func(cursor) inside ONE serializable transaction, retrying the whole
    block on transient failures (40001 serialization, connection drops).

    This is the primitive behind bi-temporal invalidation: invalidate-old +
    insert-new must be atomic, and must survive a node dying mid-commit.
    """
    attempt = 0
    while True:
        attempt += 1
        try:
            with connection() as conn:
                with conn.cursor() as cur:
                    result = func(cur)
                conn.commit()
                return result
        except Exception as exc:  # noqa: BLE001
            if _is_transient(exc) and attempt <= retries:
                time.sleep(min(0.1 * (2 ** (attempt - 1)), 2.0))
                continue
            raise


def executescript(sql_text: str) -> None:
    """Run a multi-statement SQL script (used by migrate)."""
    with connection() as conn, conn.cursor() as cur:
        cur.execute(sql_text)


def executemany(sql: str, rows: Iterable[Sequence[Any]]) -> None:
    with connection() as conn, conn.cursor() as cur:
        cur.executemany(sql, list(rows))
