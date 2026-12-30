#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7c/validate.sh
for script in phase7d/*.sh phase7d/overlay/77-remaining-runtime; do bash -n "$script"; done
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash phase7d/assemble-overlay.sh "$tmp"
for name in patch_phase7d.py check_phase7d.py phase7d-pygam.txt 99-ratos-kalico-board-aliases.rules patch_configurator.py; do cmp "$tmp/files/$name" "phase7d/overlay/files/$name"; done
cmp "$tmp/files/patch_ui.py" phase7c-ui/patch_ui.py
cmp "$tmp/files/patch_firmware_preview.py" phase7c-ui2/patch_firmware_preview.py
for path in phase7c-ui/tests phase7c-ui2/tests phase7d/tests; do PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s "$path" -v; done
echo 'Phase 7D local static validation passed; actual model fit and native executor tests are required in the ARM64 image build.'
