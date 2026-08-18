"""Changefeed demo: watch memory form in real time.

A core (sinkless) CHANGEFEED on semantic_facts streams every new/updated fact
over a SQL connection. In the video this is the split-screen "memory formed"
moment — an agent in one country learns something and a watcher (or an agent in
another country) sees it instantly. In production the same CHANGEFEED targets a
webhook/Lambda sink.

Run against the LOCAL cluster (rangefeed enabled by start-single-node dev use):
    COCKROACH_URL=postgresql://root@localhost:26257/defaultdb?sslmode=disable \\
        uv run python -m demo.changefeed_demo
"""

from __future__ import annotations

import json
import os
import pty
import select
import subprocess
import threading
import time

import psycopg

URL = os.environ.get("COCKROACH_URL", "postgresql://root@localhost:26257/defaultdb?sslmode=disable")
CRDB = os.environ.get("CRDB", "cockroach")


def _enable_rangefeed() -> None:
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        try:
            cur.execute("SET CLUSTER SETTING kv.rangefeed.enabled = true;")
        except Exception:  # noqa: BLE001 — Cloud may restrict; ignore
            pass


def watch(captured: list, proc_holder: list) -> None:
    """Stream the changefeed via the cockroach CLI. A PTY makes cockroach
    line-buffer stdout (it block-buffers when it sees a plain pipe)."""
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        [CRDB, "sql", "--url", URL, "--format=tsv", "-e",
         "EXPERIMENTAL CHANGEFEED FOR semantic_facts WITH no_initial_scan"],
        stdout=slave, stderr=subprocess.DEVNULL, close_fds=True,
    )
    os.close(slave)
    proc_holder.append(proc)
    buf = b""
    deadline = time.monotonic() + 28
    while len(captured) < 4 and time.monotonic() < deadline:
        r, _, _ = select.select([master], [], [], 1.0)
        if not r:
            continue
        try:
            data = os.read(master, 65536)
        except OSError:
            break
        if not data:
            break
        buf += data
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            parts = line.decode("utf-8", "replace").rstrip("\r").split("\t")
            if len(parts) < 3 or parts[0] == "table":
                continue
            val = parts[2]
            if val.startswith('"') and val.endswith('"'):  # un-TSV-quote
                val = val[1:-1].replace('""', '"')
            try:
                after = (json.loads(val).get("after")) or {}
            except json.JSONDecodeError:
                continue
            if after.get("fact"):
                captured.append(after)
                print(f"  📡 memory formed → [{after.get('country')}] "
                      f"{str(after.get('fact'))[:64]}")
    os.close(master)


def main() -> int:
    _enable_rangefeed()
    print("=== Changefeed: streaming new memories in real time ===")
    captured: list = []
    proc_holder: list = []
    t = threading.Thread(target=watch, args=(captured, proc_holder), daemon=True)
    t.start()
    time.sleep(10.0)  # the CLI needs a few seconds to open the feed + checkpoint

    print("• writing 4 facts…")
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        zero = "[" + ",".join(["0"] * 1024) + "]"
        for i, (country, fact) in enumerate([
            ("GT", "Nuevo corte en la CA-1 por protesta, desvio por RN-14."),
            ("AR", "Piquete en Ruta 9 cerca de Rosario, demoras de 2h."),
            ("UY", "Temporal en la costa, se suspenden salidas a Punta del Este."),
            ("GT", "Aduana Pedro de Alvarado con demora por inspeccion."),
        ]):
            cur.execute(
                "INSERT INTO semantic_facts (country,subject,fact,embedding,importance) "
                "VALUES (%s,%s,%s,%s::VECTOR,0.6)",
                (country, f"changefeed-demo-{i}", fact, zero),
            )
            time.sleep(0.6)

    t.join(timeout=8)
    if proc_holder:
        proc_holder[0].terminate()
    ok = len(captured) >= 3
    print(f"\nRESULT: {'PASS' if ok else 'PARTIAL'} — {len(captured)}/4 memory-formed events streamed live")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
