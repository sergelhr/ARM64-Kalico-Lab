#!/usr/bin/env bash
set -Eeuo pipefail
cd /home/pi/ratos-configurator/src
url=http://127.0.0.1:3039/configure
log=$(mktemp)
node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3039 >"$log" 2>&1 &
pid=$!
cleanup() { kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; cat "$log"; rm -f "$log"; }
trap cleanup EXIT
for i in $(seq 1 60); do
    if curl -fsS --max-time 5 "$url/wizard" >/dev/null; then break; fi
    kill -0 "$pid"; sleep 2
done
curl -fsS --max-time 20 "$url/wizard" >/dev/null
python3 /files/consolidated/phase7h/smoke_api.py /files/consolidated/phase7h/tests/synthetic-smoke-profile.json
PYTHONPATH=/files/consolidated/phase7h python3 - <<'PY'
import json
from smoke_api import post
from pathlib import Path
# Exercise independent native catalogue families, sizes, boards and two tools.
for filename, size in (("voron-v24-300.json", 300), ("voron-v24-300.json", 350),
                       ("minion-config.json", None), ("v-core-200.json", 200),
                       ("prusa-mk3s.json", None), ("idex-config.json", 400)):
    fixture=json.loads((Path("__tests__/fixtures")/filename).read_text())
    if size is not None: fixture["size"]=size
    if fixture["printer"] == "voron-v24": fixture["performanceMode"]=False
    code, response=post("printer.exportReviewBundle", {"config":fixture})
    assert code==200, (filename,code,response)
    d=response["result"]["data"]
    assert d["configuration"]["printer"]==fixture["printer"] and not d["operational"] and not d["printer_config_activated"]
    files={f["fileName"]:f["content"] for f in d["files"]}
    assert len(files)==len(d["files"]) and {"RatOS.cfg","printer.cfg"}<=set(files)
    assert "[include RatOS.cfg]" in files["printer.cfg"]
    print(filename, "catalogue export passed")
PY
curl -fsS --max-time 30 --get --data-urlencode 'input={"boardPath":"/home/pi/ratos-configurator/configuration/boards/btt-manta-m8p-20/"}' "$url/api/trpc/mcu.firmwareReview" | python3 -c 'import json,sys; assert json.load(sys.stdin)["result"]["data"] is None'
for route in mcu.boardVersion kill; do
    [[ "$(curl -s -o /dev/null -w '%{http_code}' "$url/api/trpc/$route")" == 403 ]]
done
for route in mcu.compile mcu.flashViaPath mcu.dfuFlash reboot; do
    [[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' --data '{}' "$url/api/trpc/$route")" == 403 ]]
done
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$url/api/debug-zip")" == 403 ]]
kill -0 "$pid"
echo 'Consolidated Configurator export and mutation guards passed'
