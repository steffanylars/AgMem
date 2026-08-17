#!/usr/bin/env bash
# Kill all 3 nodes of a region to simulate a full region (AWS AZ) outage.
# The cluster (SURVIVE REGION FAILURE) keeps serving from the other two regions;
# point the app at a surviving node and the agent's next turn has full memory.
#
# Usage:   demo/resilience/kill_region.sh gt|ar|uy
set -euo pipefail

REGION="${1:-gt}"
BASE="$(cd "$(dirname "$0")" && pwd)"
DATA="$BASE/cockroach-data"

case "$REGION" in
  gt) NODES=(1 2 3) ; SURVIVOR=26004 ;;
  ar) NODES=(4 5 6) ; SURVIVOR=26001 ;;
  uy) NODES=(7 8 9) ; SURVIVOR=26001 ;;
  *) echo "unknown region: $REGION (use gt|ar|uy)"; exit 1 ;;
esac

echo "• killing region '$REGION' (nodes ${NODES[*]}) …"
for n in "${NODES[@]}"; do
  pid_file="$DATA/node$n.pid"
  if [[ -f "$pid_file" ]]; then
    kill -9 "$(cat "$pid_file")" 2>/dev/null || true
    rm -f "$pid_file"
    echo "  ✗ node$n down"
  fi
done

echo
echo "region '$REGION' is DOWN. Repoint the app at a survivor:"
echo "  export COCKROACH_URL='postgresql://root@localhost:${SURVIVOR}/defaultdb?sslmode=disable'"
echo "The agent's next turn reads memory from the surviving regions. RPO = 0."
