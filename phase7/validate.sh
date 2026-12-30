#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase6/validate-host-fixes.sh
for script in phase7/assemble-overlay.sh phase7/overlay/70-runtime-review; do bash -n "$script"; done
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash phase7/assemble-overlay.sh "$tmp"
test -x "$tmp/70-runtime-review"
cmp "$tmp/files/check_phase7_runtime.py" phase7/overlay/files/check_phase7_runtime.py
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase7/tests -v
echo 'Phase 7A local static validation passed; device imports are tested in the image build.'
