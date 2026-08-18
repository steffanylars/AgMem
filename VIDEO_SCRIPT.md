# Torre de Control — 3-minute video script

> Rule: the number that hurts in the first 5 seconds; live demo before 0:60; sell the
> decision, not the screens. Every beat below is verified working.

**Pre-roll setup (off camera):**
`demo/resilience/start_cluster.sh` (9-node cluster up), app pointed at an AR node,
browser on `http://localhost:8099`, a terminal ready.

---

## 0:00–0:20 — The number that hurts
> "A courier across 3 countries loses the state of thousands of shipments if its
> database blinks for 10 minutes. Torre de Control survived the **complete loss of a
> region** mid-conversation — zero forgotten packages. RPO zero."

Show the architecture diagram (one breath), then cut to the app.

## 0:20–1:00 — Live demo (recall + gate)
- Type in the chat: *"Hay un derrumbe en la ruta a Huehuetenango, suma 3 horas."*
- Agent **recalls** the CA-1 / Chimaltenango landslide incident (memory chips light up).
- Proposes a reroute → the **MILP gate APPROVES** (green badge: cost, vehicles, shipments).
- Right panel: point at the **Memory Inspector** — active facts with importance bars.
- Type a contradiction: *"La ruta 5 a Tacuarembó ahora está cerrada."* → click the
  subject → the **validity timeline** shows the old fact struck-through (invalidated)
  and the new one ACTIVE. "We don't overwrite memory. We invalidate it."

## 1:00–1:50 — The moment: kill a region
- Split terminal. `demo/resilience/kill_region.sh gt` — 3 nodes drop.
- Back to the agent (now talking to an AR survivor node): *"Recordame el incidente de
  la CA-1."*
- It answers with **full GT memory intact**. Recovery timer on screen (~0.7s first turn).
- "The GT region is gone. The memory lived in AR and UY too. The app retried onto a
  surviving replica. This is the CockroachDB resilience demo — with our agent as the hero."

## 1:50–2:30 — Concurrency proof
- Run `uv run python -m demo.concurrency_demo 10`.
- On screen: **10 workers, 30 tasks, DOUBLE-CLAIMS: 0**, queue drained.
- "Two agents fired at the same dispatch task — one wins, zero duplicates. This is the
  *default* isolation level. We didn't touch it. Exactly-once, for free."

## 2:30–3:00 — Numbers + honest limitations
- Ablation table: **memory OFF 0% → ON 80% hit@5**, p95 2.4 ms.
- Cost table: dev ≈ $0, prod ≈ $2.4–4.6k (the price of RPO=0).
- One honest-limitations line (offline embeddings; multi-region isn't free-tier).
- End card: public repo + demo URL. "Memory that survives the region. That's the point."

---

### One-liners to have ready for judges
- *"CockroachDB is the agent's only memory layer — four memory types, one database."*
- *"Bi-temporal agent memory in pure SQL — the Zep model as four columns and `AS OF SYSTEM TIME`."*
- *"The LLM proposes; a MILP optimizer approves. The model never touches the fleet."*
