"""Schema applies cleanly and has the properties memory depends on."""

from __future__ import annotations

from app.db import run


def test_all_tables_exist():
    tables = {r["table_name"] for r in run("SELECT table_name FROM [SHOW TABLES]", fetch="all")}
    assert {
        "shipments",
        "dispatch_tasks",
        "memory_events",
        "semantic_facts",
        "scratch_memory",
        "vehicles",
    } <= tables


def test_scratch_memory_has_ttl():
    ddl = run("SELECT create_statement FROM [SHOW CREATE TABLE scratch_memory]", fetch="one")
    assert "ttl_expire_after" in ddl["create_statement"]


def test_semantic_facts_has_vector_index():
    ddl = run("SELECT create_statement FROM [SHOW CREATE TABLE semantic_facts]", fetch="one")["create_statement"]
    assert "VECTOR INDEX" in ddl
    assert "VECTOR(1024)" in ddl


def test_dispatch_status_check_constraint():
    ddl = run("SELECT create_statement FROM [SHOW CREATE TABLE dispatch_tasks]", fetch="one")["create_statement"]
    assert "CHECK" in ddl and "pending" in ddl
