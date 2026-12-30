#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
bash phase7b/assemble-overlay.sh "$dest"
cp -a phase7c/overlay/. "$dest/"
bash -n "$dest/76-beacon-homing"
test -x "$dest/76-beacon-homing"
