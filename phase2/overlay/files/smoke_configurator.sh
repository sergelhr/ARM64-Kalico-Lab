#!/usr/bin/env bash
set -euo pipefail
cd "${1:?app directory required}"
url=http://127.0.0.1:3038/configure
log=$(mktemp)
# Direct child, so cleanup never kills the host's real Klipper/Moonraker services.
node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3038 >"$log" 2>&1 &
pid=$!
cleanup() { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; cat "$log"; rm -f "$log"; }
trap cleanup EXIT
for i in $(seq 1 60); do
    if curl --silent --fail --max-time 5 "$url/wizard" >/dev/null; then break; fi
    kill -0 "$pid"
    sleep 2
done
curl --silent --show-error --fail --max-time 20 "$url/wizard" >/dev/null
# Confirm actual tRPC JSON includes both printer names.
curl --silent --show-error --fail --max-time 45 "$url/api/trpc/printer.printers" | python3 -c '
import json, sys
response=json.load(sys.stdin)
data=response["result"]["data"]
names={(p["manufacturer"],p["name"]) for p in data}
assert ("Voron Design","V2.4") in names, names
assert ("Rat Rig","V-Core 3.2H") in names, names
print("Both printer families returned by Configurator API")
'
# "kill" is a query upstream: must be denied without killing Next.
[[ "$(curl --silent --output /dev/null --write-out '%{http_code}' "$url/api/trpc/kill")" == 403 ]]
[[ "$(curl --silent --output /dev/null --write-out '%{http_code}' -X POST -H 'Content-Type: application/json' --data '{}' "$url/api/trpc/reboot")" == 403 ]]
kill -0 "$pid"
echo "Preview smoke checks passed"
