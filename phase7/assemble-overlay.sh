#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
bash phase6/assemble-overlay.sh "$dest"
cp -a phase7/overlay/. "$dest/"
bash -n "$dest/70-runtime-review"
test -x "$dest/70-runtime-review"
