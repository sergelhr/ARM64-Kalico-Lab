#!/usr/bin/env bash
set -Eeuo pipefail
cd "${1:?app directory}"
review=${2:?generated-configs.json}
log=$(mktemp)
node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3039 >"$log" 2>&1 &
pid=$!
cleanup() { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; cat "$log"; rm -f "$log"; }
trap cleanup EXIT
python3 /files/smoke_phase4_api.py "$review"
kill -0 "$pid"
