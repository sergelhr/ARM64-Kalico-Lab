#!/usr/bin/env bash
set -Eeuo pipefail
cd /home/pi/ratos-configurator/src
url=http://127.0.0.1:3039/configure
bundle=/files/consolidated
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
python3 "$bundle/release/controls/smoke.py" "$url"
python3 "$bundle/release/controls/smoke-usb.py" "$url"
# Verify persistent snapshots on an untested catalogue family and an IDEX
# selection. Clean up the generated smoke snapshots; never call Apply.
PYTHONPATH="$bundle/phase7h" python3 - <<'PY2'
import json, shutil
from pathlib import Path
from smoke_api import post
base=Path('/var/lib/ratos-kalico-preview/data/saved-configurations')
for filename in ('minion-config.json','idex-config.json'):
    fixture=json.loads((Path('__tests__/fixtures')/filename).read_text())
    code,response=post('printer.exportReviewBundle',{'config':fixture,'persist':True})
    assert code==200,(filename,code,response)
    d=response['result']['data']; saved=Path(d['saved_path'])
    assert saved.parent==base and saved.is_dir() and not saved.is_symlink()
    try:
        assert not d['printer_config_activated']
        for f in d['files']:
            assert (saved/f['fileName']).read_text()==f['content']
    finally:
        shutil.rmtree(saved)
    print(filename,'persistent catalogue save passed')
PY2

# The native parser checks actual generated configuration, not just
# a synthetic list of motor names. All includes stay in a private tempdir.
PYTHONPATH="$bundle/phase7h:$bundle/release/phase10" /home/pi/klippy-env/bin/python - <<'PY'
import json
from pathlib import Path
from smoke_api import post
from audit_candidate import parse, validate_bundle
from xy_review import inspect
fixture=json.loads(Path("/files/consolidated/phase7h/tests/synthetic-smoke-profile.json").read_text())
code, response=post("printer.exportReviewBundle", {"config":fixture})
assert code==200, response
cfg, _ = parse(Path("/home/pi/ratos-configurator"), Path("/home/pi/klipper"),
               validate_bundle(response["result"]["data"]))
report=inspect(cfg)
assert report["all_native_xy_checks_passed"], report
assert not report["force_move_enabled"], report
# Fail at schema validation before saving, broker connection or MCU I/O.
for fields in ({"persist":True,"apply":True,"isolated":False},{"persist":False,"apply":False}):
    bad,body=post("printer.exportReviewBundle",{"config":fixture,**fields})
    assert bad==400,(bad,body)

print("Four native XY motors and reviewed Manta mapping passed the native parser.")
PY
# Invalid requests never enter the firmware broker. No valid flash or identify.
python3 - "$url" <<'PY'
import json,sys,urllib.request,urllib.error
for route, body in (
    ("candidateIdentify",{"board":"ldo-orbitool-o2s-t0","confirmed":False}),
    ("candidateIdentify",{"board":"unknown-board","confirmed":True}),
    ("candidateFlash",{"board":"btt-manta-m8p-20","sha256":"0"*64,"confirmed":False}),
):
    req=urllib.request.Request(sys.argv[1]+"/api/trpc/mcu."+route,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    try:
        urllib.request.urlopen(req,timeout=10)
        raise RuntimeError("Unexpected success")
    except urllib.error.HTTPError as e:
        assert e.code==400,(route,e.code)
PY
echo 'Phase 10 offline catalogue and native hybrid XY checks passed.'
