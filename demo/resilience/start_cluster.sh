#!/usr/bin/env bash
# Start a 9-node, 3-region (gt/ar/uy) local CockroachDB cluster that SURVIVES a
# full region failure, then apply schema + seed and make the memory tables
# REGIONAL BY ROW keyed on country (data residency by design).
#
# This is the VIDEO cluster. Multi-region on CockroachDB Cloud is not free-tier
# (see README limitations) — locally it's free and the demo is identical.
#
# Usage:   demo/resilience/start_cluster.sh
set -euo pipefail

CRDB="${CRDB:-cockroach}"
BASE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$BASE/../.." && pwd)"
DATA="$BASE/cockroach-data"
REGIONS=(gt gt gt ar ar ar uy uy uy)
JOIN="localhost:26001,localhost:26004,localhost:26007"

echo "• wiping $DATA"
"$BASE/stop_cluster.sh" >/dev/null 2>&1 || true
rm -rf "$DATA"; mkdir -p "$DATA"

echo "• starting 9 nodes (3 per region)…"
for i in $(seq 0 8); do
  n=$((i+1)); sql=$((26001+i)); http=$((8091+i)); region=${REGIONS[$i]}
  "$CRDB" start --insecure \
    --store="$DATA/node$n" \
    --listen-addr="localhost:$sql" \
    --http-addr="localhost:$http" \
    --locality="region=$region,az=$region-$n" \
    --join="$JOIN" \
    --cache=64MiB --max-sql-memory=128MiB \
    --background --pid-file="$DATA/node$n.pid"
done

sleep 4
echo "• cockroach init"
"$CRDB" init --insecure --host=localhost:26001 2>/dev/null || true
sleep 4

echo "• configuring multi-region survival"
"$CRDB" sql --insecure --host=localhost:26001 <<'SQL'
ALTER DATABASE defaultdb SET PRIMARY REGION 'gt';
ALTER DATABASE defaultdb ADD REGION 'ar';
ALTER DATABASE defaultdb ADD REGION 'uy';
ALTER DATABASE defaultdb SURVIVE REGION FAILURE;
SQL

echo "• applying schema + seed against the cluster"
export COCKROACH_URL="postgresql://root@localhost:26001/defaultdb?sslmode=disable"
export OFFLINE_MODE="${OFFLINE_MODE:-1}"
( cd "$REPO" && uv run python -m db.migrate && uv run python -m db.seed )

echo "• pinning memory rows to their country's region (REGIONAL BY ROW)"
"$CRDB" sql --insecure --host=localhost:26001 <<'SQL'
ALTER TABLE semantic_facts
  ADD COLUMN region crdb_internal_region
  AS (CASE country WHEN 'AR' THEN 'ar' WHEN 'UY' THEN 'uy' ELSE 'gt' END) STORED;
ALTER TABLE memory_events
  ADD COLUMN region crdb_internal_region
  AS (CASE country WHEN 'AR' THEN 'ar' WHEN 'UY' THEN 'uy' ELSE 'gt' END) STORED;
ALTER TABLE semantic_facts ALTER COLUMN region SET NOT NULL;
ALTER TABLE memory_events ALTER COLUMN region SET NOT NULL;
ALTER TABLE semantic_facts SET LOCALITY REGIONAL BY ROW AS region;
ALTER TABLE memory_events SET LOCALITY REGIONAL BY ROW AS region;
SQL

echo "• letting replicas rebalance across regions (so writes also survive a kill)…"
sleep 25

echo
echo "cluster up. SQL: $COCKROACH_URL"
echo "point the app at it:  export COCKROACH_URL='$COCKROACH_URL'"
echo "kill a region:        demo/resilience/kill_region.sh gt"
