#!/usr/bin/env bash
# Stop and clean up the local resilience cluster.
# Usage:  demo/resilience/stop_cluster.sh [--purge]
set -uo pipefail

BASE="$(cd "$(dirname "$0")" && pwd)"
DATA="$BASE/cockroach-data"

for pid_file in "$DATA"/node*.pid; do
  [[ -f "$pid_file" ]] || continue
  kill -9 "$(cat "$pid_file")" 2>/dev/null || true
  rm -f "$pid_file"
done
# belt and suspenders: kill any cockroach bound to the demo ports
pkill -9 -f "listen-addr=localhost:260(0[1-9])" 2>/dev/null || true

echo "• resilience cluster stopped"
if [[ "${1:-}" == "--purge" ]]; then
  rm -rf "$DATA"
  echo "• data purged"
fi
