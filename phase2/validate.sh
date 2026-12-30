#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase1/validate.sh
for script in phase2/overlay/20-configurator phase2/overlay/files/configurator.env phase2/overlay/files/smoke_configurator.sh phase2/custopizer.conf; do
    bash -n "$script"
done
source phase2/overlay/files/configurator.env
[[ "$CONFIGURATOR_REPO" == https://github.com/Rat-OS/RatOS-configurator.git ]]
[[ "$CONFIGURATOR_COMMIT" =~ ^[0-9a-f]{40}$ ]]
[[ "$PNPM_VERSION" == 9.14.2 ]]
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase2/tests -v
grep -Fx 'NoNewPrivileges=yes' phase2/overlay/files/ratos-configurator.service
grep -Fx 'PrivateDevices=yes' phase2/overlay/files/ratos-configurator.service
grep -Fx 'ProtectHome=read-only' phase2/overlay/files/ratos-configurator.service
grep -F -- '--hostname 127.0.0.1' phase2/overlay/files/ratos-configurator.service
# CI validates the patch and specific sizes against the real, pinned source.
if [[ "${1:-}" == --upstream ]]; then
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    git -C "$tmp" init -q
    git -C "$tmp" remote add origin "$CONFIGURATOR_REPO"
    git -C "$tmp" fetch --depth=1 origin "$CONFIGURATOR_COMMIT"
    git -C "$tmp" checkout --detach FETCH_HEAD
    [[ "$(git -C "$tmp" rev-parse HEAD)" == "$CONFIGURATOR_COMMIT" ]]
    python3 phase2/overlay/files/patch_configurator.py "$tmp"
    git -C "$tmp" diff --check
    python3 - "$tmp" <<'PY'
import json, pathlib, sys
root=pathlib.Path(sys.argv[1]) / "configuration/printers"
for printer, size, name in (("voron-v24", "350", "V2.4"), ("v-core-3-hybrid", "400", "V-Core 3.2H")):
    definition=json.loads((root / printer / "printer-definition.json").read_text())
    assert definition["name"] == name
    assert definition["sizes"][size]["x"] == int(size)
    assert definition["sizes"][size]["y"] == int(size)
    print(f"{definition['manufacturer']} {name} {size}: upstream definition found")
PY
fi
