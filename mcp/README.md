# CockroachDB Managed MCP Server

Torre de Control exposes its memory through CockroachDB's **Managed MCP Server**,
so a judge (or any MCP client like Claude Code) can introspect *"what does the
agent remember, and where is it stored?"* directly against the database — with
audit logging, read-only by default.

## Add it to Claude Code

```bash
claude mcp add --transport http cockroachdb https://cockroachlabs.cloud/mcp
```

Authenticate with a CockroachDB Cloud **service account API key** (the same
`CCLOUD_API_KEY` used by the ops agent). The managed server is **read-only by
default** and every query is **audit-logged** — provenance is a first-class
property, which matters because memory poisoning makes provenance a security
requirement (see the README "Red team notes").

## Example introspection prompts

Once connected, ask the MCP server:

1. **"What tables store the agent's memory, and what does each hold?"**
   → `shipments`, `dispatch_tasks` (task-state), `memory_events` (episodic),
   `semantic_facts` (bi-temporal semantic + vectors), `scratch_memory` (TTL).

2. **"Show me the agent's active facts about GT routes."**
   ```sql
   SELECT subject, fact, importance, valid_at
   FROM semantic_facts
   WHERE country = 'GT' AND invalid_at IS NULL
   ORDER BY importance DESC;
   ```

3. **"For subject 'ruta 5 a tacuarembo', show the full validity timeline — when
   did each fact become valid and when was it invalidated?"**
   ```sql
   SELECT fact, valid_at, invalid_at, created_at
   FROM semantic_facts
   WHERE lower(subject) = 'ruta 5 a tacuarembo'
   ORDER BY created_at;
   ```

4. **"What did the agent know on this date?"** (point-in-time audit)
   ```sql
   SELECT subject, fact FROM semantic_facts
   AS OF SYSTEM TIME '2026-08-18 12:00:00'
   WHERE country = 'GT' AND invalid_at IS NULL;
   ```

The same SQL powers the `/memory/{country}` and `/memory/{country}/timeline`
API endpoints and the in-app Memory Inspector — the MCP path just lets an
external tool ask the database directly.
