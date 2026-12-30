#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7h/validate.sh
for script in phase7i/beacon-alias.sh phase7i/assemble-overlay.sh phase7i/overlay/79-beacon-alias phase7i/repair-navigation.sh; do bash -n "$script"; done
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash phase7i/assemble-overlay.sh "$tmp"
cmp phase7i/overlay/files/99-ratos-kalico-beacon.rules "$tmp/files/99-ratos-kalico-beacon.rules"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase7i/tests -v
echo 'Phase 7I local review validation passed; native full-tree re-audit requires the CM5.'
