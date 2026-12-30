#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
bash phase7d/assemble-overlay.sh "$dest"
cp -a phase7e/overlay/. "$dest/"
python3 - "$dest" <<'PY'
from pathlib import Path
import sys
d=Path(sys.argv[1])
def change(rel,a,b):
    p=d/rel;s=p.read_text()
    assert s.count(a)==1,(rel,a)
    p.write_text(s.replace(a,b,1))
node="/opt/ratos-kalico-node-v22.24.0/bin"
change("20-configurator",'apt-get install -y --no-install-recommends nodejs npm\nnpm install --global "pnpm@$PNPM_VERSION"',f'bash /files/install-node22.sh\nexport PATH="{node}:$PATH"')
for rel in ("20-configurator","30-compatibility","40-generation","50-hardware-review"):
    change(rel,'as_pi() { runuser -u pi -- env HOME=/home/pi "$@"; }',f'as_pi() {{ runuser -u pi -- env HOME=/home/pi PATH="{node}:$PATH" "$@"; }}')
change("files/ratos-configurator.service","ExecStart=/usr/bin/node ",f"Environment=PATH={node}:/usr/local/bin:/usr/bin:/bin\nExecStart={node}/node ")
change("77-remaining-runtime","Continue without firmware validation","Continue to configuration review")
# Each image stage executes in a separate shell. Do not rely on Phase 2's
# exported PATH surviving into the Phase 3 smoke test.
change("files/smoke_configurator.sh", 'cd "${1:?app directory required}"', f'''export PATH="{node}:$PATH"
node_bin="{node}/node"
if [[ ! -x "$node_bin" ]] || [[ "$("$node_bin" --version)" != v22.24.0 ]]; then
    echo "Pinned Node v22.24.0 missing or invalid at $node_bin" >&2
    exit 1
fi
cd "${{1:?app directory required}}"''')
change("files/smoke_configurator.sh", "node node_modules/next/dist/bin/next start", '"$node_bin" node_modules/next/dist/bin/next start')
change("files/smoke_configurator.sh", '    kill -0 "$pid"', '    kill -0 "$pid" 2>/dev/null || { echo "Configurator smoke server exited before becoming ready" >&2; exit 1; }')
p=d/"files/smoke_configurator.sh"
s=p.read_text()
a='echo "Preview smoke checks passed'
b="""curl -fsS --max-time 30 --get --data-urlencode 'input={"boardPath":"/home/pi/ratos-configurator/configuration/boards/btt-manta-m8p-20/"}' "$url/api/trpc/mcu.firmwareReview" | python3 -c 'import json,sys; assert json.load(sys.stdin)["result"]["data"] is None'
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$url/api/trpc/mcu.boardVersion")" == 403 ]]
for blocked in mcu.compile mcu.flashViaPath mcu.dfuFlash; do
    [[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' --data '{}' "$url/api/trpc/$blocked")" == 403 ]]
done
kill -0 "$pid"
echo "Preview smoke checks passed"""
assert s.count(a)==1
p.write_text(s.replace(a,b))
PY
for f in 20-configurator 30-compatibility 40-generation 50-hardware-review 77-remaining-runtime 78-firmware-review files/smoke_configurator.sh; do bash -n "$dest/$f"; done
