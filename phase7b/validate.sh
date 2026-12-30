#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7/validate.sh
for script in phase7b/assemble-overlay.sh phase7b/build-local.sh phase7b/overlay/75-core-runtime; do bash -n "$script"; done
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash phase7b/assemble-overlay.sh "$tmp"
test -x "$tmp/75-core-runtime"
cmp "$tmp/files/check_phase7b.py" phase7b/overlay/files/check_phase7b.py
cmp "$tmp/files/patch_phase7b.py" phase7b/overlay/files/patch_phase7b.py
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase7b/tests -v
echo 'Phase 7B local static validation passed; native lifecycle qualification is required during ARM64 build.'
