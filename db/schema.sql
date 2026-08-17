-- Torre de Control — schema
-- CockroachDB v25.2+ (developed & tested on v26.2). C-SPANN vector indexes,
-- row-level TTL, bi-temporal columns, serializable task queue.
--
-- CockroachDB is the agent's ONLY memory layer:
--   working   -> scratch_memory   (native TTL decay)
--   episodic  -> memory_events     (append-only log)
--   semantic  -> semantic_facts    (bi-temporal + C-SPANN vectors)
--   procedural/task-state -> dispatch_tasks (serializable claim queue)
--
-- Vector indexes are GA & enabled by default on recent versions; on older
-- clusters migrate.py enables the feature flag first (and ignores failure).

-- ---------------------------------------------------------------------------
-- 1. shipments — the operational objects being dispatched.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS shipments (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    country     STRING NOT NULL,                 -- 'GT' | 'AR' | 'UY'
    origin      STRING,
    destination STRING,
    status      STRING DEFAULT 'pending',
    priority    INT DEFAULT 3,                   -- 1 = highest
    weight_kg   FLOAT DEFAULT 10,                -- for the MILP capacity constraint
    due_by      TIMESTAMPTZ,                     -- delivery time window (MILP)
    created_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS shipments_country_status_idx ON shipments (country, status);

-- ---------------------------------------------------------------------------
-- 2. dispatch_tasks — procedural / task-state memory.
--    Serializable isolation (CockroachDB default) makes the claim atomic:
--    two concurrent agents can NEVER double-claim the same task.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dispatch_tasks (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shipment_id UUID REFERENCES shipments (id),
    kind        STRING,                          -- 'dispatch' | 'reroute' | ...
    status      STRING DEFAULT 'pending'
                CHECK (status IN ('pending', 'claimed', 'done', 'failed')),
    claimed_by  STRING,
    claimed_at  TIMESTAMPTZ,
    payload     JSONB,
    result      JSONB,
    created_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS dispatch_tasks_status_idx ON dispatch_tasks (status, created_at);

-- ---------------------------------------------------------------------------
-- 3. memory_events — episodic memory: append-only event log.
--    (In the multi-region demo this becomes REGIONAL BY ROW so GT events
--     physically live in the GT region — data residency by design.)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS memory_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    country     STRING,
    actor       STRING,                          -- 'user' | 'agent' | 'system' | 'gate'
    event_type  STRING,                          -- 'incident' | 'reroute_proposed' | ...
    content     STRING,
    meta        JSONB,
    occurred_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS memory_events_country_time_idx ON memory_events (country, occurred_at DESC);

-- ---------------------------------------------------------------------------
-- 4. semantic_facts — bi-temporal semantic memory (the Zep model in pure SQL).
--    Facts are NEVER deleted or updated in place. A contradiction sets
--    invalid_at=now() on the old row and INSERTs a new row, in ONE
--    serializable transaction. Active facts = WHERE invalid_at IS NULL.
--    Point-in-time audit = query with AS OF SYSTEM TIME.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS semantic_facts (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    country      STRING NOT NULL,
    subject      STRING,                         -- what the fact is about (route, client, ...)
    fact         STRING NOT NULL,
    embedding    VECTOR(1024),                   -- amazon.titan-embed-text-v2 -> 1024 dims
    source_event UUID REFERENCES memory_events (id),  -- provenance
    importance   FLOAT DEFAULT 0.5,
    -- event time (when the fact was/is true in the world)
    valid_at     TIMESTAMPTZ DEFAULT now(),
    invalid_at   TIMESTAMPTZ,
    -- system time (when we recorded / superseded it)
    created_at   TIMESTAMPTZ DEFAULT now(),
    expired_at   TIMESTAMPTZ,
    VECTOR INDEX (country, embedding)            -- C-SPANN, prefixed by country
);
-- Partial index to make "active facts" lookups cheap.
CREATE INDEX IF NOT EXISTS semantic_facts_active_idx
    ON semantic_facts (country, subject) WHERE invalid_at IS NULL;

-- ---------------------------------------------------------------------------
-- 5. scratch_memory — working memory with native Ebbinghaus-style decay.
--    Rows self-expire via row-level TTL; no cron of our own.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scratch_memory (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id STRING,
    content    STRING,
    created_at TIMESTAMPTZ DEFAULT now()
) WITH (ttl_expire_after = '2 hours', ttl_job_cron = '*/10 * * * *');
CREATE INDEX IF NOT EXISTS scratch_memory_session_idx ON scratch_memory (session_id);

-- ---------------------------------------------------------------------------
-- 6. vehicles — synthetic fleet, seeded, consumed only by the MILP gate.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vehicles (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    country     STRING NOT NULL,
    plate       STRING,
    capacity_kg FLOAT DEFAULT 800,
    max_hours   FLOAT DEFAULT 8,                 -- driver-hours constraint
    hourly_cost FLOAT DEFAULT 20,
    created_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS vehicles_country_idx ON vehicles (country);
