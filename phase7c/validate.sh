#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7b/validate.sh
for script in phase7c/assemble-overlay.sh phase7c/build-local.sh phase7c/overlay/76-beacon-homing; do bash -n "$script"; done
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash phase7c/assemble-overlay.sh "$tmp"
test -x "$tmp/76-beacon-homing"
for name in check_phase7c.py patch_phase7c.py ratos_beacon_compat.py; do cmp "$tmp/files/$name" "phase7c/overlay/files/$name"; done
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase7c/tests -v
echo 'Phase 7C local static validation passed; native lifecycle qualification is required during ARM64 build.'
