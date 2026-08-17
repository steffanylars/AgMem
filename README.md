# Torre de Control 🗼

**A logistics dispatch agent whose memory survives region failure.**
CockroachDB is the agent's *only* memory layer — episodic, semantic, and task-state
memory all live in one distributed SQL database. Kill database nodes mid-conversation
and the agent's next turn still has full memory. **RPO = 0.**

> Built for the CockroachDB × AWS *"Build with Agentic Memory"* hackathon.

---

## The number that hurts

A courier operating across 3 countries loses the state of thousands of shipments if its
database goes down for 10 minutes. Torre de Control's dispatch agent survives the **complete
loss of an AWS region mid-conversation** — with zero forgotten packages.

*(Full ablation + latency numbers below once the eval harness runs.)*

---

## Architecture

```mermaid
%% filled in Phase 10
flowchart LR
  U[User / webhook] --> API[FastAPI on AWS Lambda]
  API --> AG[LangGraph agent]
  AG -->|LLM + embeddings| BR[Amazon Bedrock]
  AG -->|episodic / semantic / task-state / working memory| CRDB[(CockroachDB)]
  AG -->|propose reroute| GATE[MILP gate — PuLP/CBC]
```

## Status

Under active construction — see phase checklist in commit history.

- [ ] Phase 1 — scaffold
- [ ] Phase 2 — schema + migrate + seed
- [ ] Phase 3 — memory package
- [ ] Phase 4 — agent + MILP gate
- [ ] Phase 5 — API + UI
- [ ] Phase 6 — AWS deploy
- [ ] Phase 7 — concurrency + eval demos
- [ ] Phase 8 — resilience demo
- [ ] Phase 9 — ccloud / MCP / skills / changefeed
- [ ] Phase 10 — final README + video script + red-team

<!-- SECTIONS TO FINALIZE IN PHASE 10:
 - CockroachDB tools used and HOW (map to code paths)
 - AWS services and how
 - Quickstart (<10 commands)
 - Ablation table (memory ON/OFF)
 - Concurrency proof output
 - Bi-temporal memory explained in 5 lines with the SQL
 - Cost estimate table
 - Limitations & honest notes
 - Red team notes
 - References
-->
