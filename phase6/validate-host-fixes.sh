#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
for script in phase6/assemble-overlay.sh phase6/overlay/60-host-fixes phase6/overlay/65-beacon-screen; do bash -n "$script"; done
grep -Fx 'KERNEL=="vcio", GROUP="video", MODE="0660"' phase6/overlay/files/99-ratos-kalico-vcio.rules
[[ "$(wc -l < phase6/overlay/files/99-ratos-kalico-vcio.rules)" -eq 1 ]]
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash phase6/assemble-overlay.sh "$tmp"
test -x "$tmp/60-host-fixes"
test -x "$tmp/65-beacon-screen"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase6/tests -v
echo 'Phase 6 host-fix overlay assembly passed'
