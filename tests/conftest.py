"""Test setup — an isolated `torre_test` database on the local cluster.

Env is set BEFORE importing anything from app so the connection pool targets
the test DB. Requires a local CockroachDB node (see demo/resilience or just
`cockroach start-single-node --insecure`).
"""

from __future__ import annotations

import os

import psycopg
import pytest

_TEST_DB = "torre_test"
_BASE = "postgresql://root@localhost:26257/defaultdb?sslmode=disable"

os.environ["COCKROACH_URL"] = f"postgresql://root@localhost:26257/{_TEST_DB}?sslmode=disable"
os.environ["OFFLINE_MODE"] = "1"

# Create the test database before app.db opens a pool against it.
with psycopg.connect(_BASE, autocommit=True) as _c:
    _c.execute(f"CREATE DATABASE IF NOT EXISTS {_TEST_DB}")


@pytest.fixture(scope="session", autouse=True)
def _prepare_db():
    from db import migrate, seed

    assert migrate.main() == 0
    assert seed.main() == 0
    yield
