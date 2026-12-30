#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
bash phase7/assemble-overlay.sh "$dest"
cp -a phase7b/overlay/. "$dest/"
bash -n "$dest/75-core-runtime"
test -x "$dest/75-core-runtime"
