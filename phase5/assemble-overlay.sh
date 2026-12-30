#!/usr/bin/env bash
# Assemble Phase 5 without modifying the already validated older phase overlays.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
mkdir -p "$dest"
[[ -z "$(ls -A "$dest")" ]]
for phase in 1 2 3 4 5; do cp -a "phase$phase/overlay/." "$dest/"; done
python3 - "$dest/20-configurator" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text()
anchor = 'as_pi python3 /files/patch_configurator.py "$repo"'
assert s.count(anchor) == 1
p.write_text(s.replace(anchor, anchor + '\nas_pi python3 /files/patch_phase5.py "$repo"', 1))
PY
bash -n "$dest/20-configurator"
