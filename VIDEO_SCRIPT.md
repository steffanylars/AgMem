# Torre de Control — 3-minute video script

> Shot-by-shot. Finalized in Phase 10. Rule: number that hurts in the first 5 seconds,
> live demo before 0:60, sell the decision (not the screens).

## 0:00–0:20 — The number that hurts
- On camera / voiceover: "A courier across 3 countries loses thousands of shipments'
  state if its database blinks for 10 minutes."
- Cut to one architecture diagram (Mermaid render). One breath.

## 0:20–1:00 — Live demo
- Disruption arrives (webhook): road closure near Chimaltenango.
- Agent recalls the semantic memory of past incidents, proposes a reroute.
- MILP gate APPROVES (capacity + time windows hold).
- Changefeed notifies the agent in another country in real time (split screen).

## 1:00–1:50 — The moment: kill a region
- `demo/resilience/kill_region.sh gt` kills the 3 nodes of the primary region
  mid-conversation.
- Agent answers the *next* turn with memory intact. Recovery timer on screen.

## 1:50–2:30 — Concurrency proof
- Fire two agents at the same task simultaneously. One wins, zero duplicates.
- "This is the *default* isolation level. We didn't touch it."

## 2:30–3:00 — Numbers + honest limitations
- Ablation table: memory ON vs OFF. p50/p95 recall latency. Monthly cost table.
- Honest limitations slide. Repo + demo URL on screen.
