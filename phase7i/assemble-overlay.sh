#!/usr/bin/env bash
# Optional next fresh preview image: 7E base + exact Beacon alias.
# Later 7G/7H/7I target checks are still required; no physical evidence baked in.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
bash phase7e/assemble-overlay.sh "$dest"
cp -a phase7i/overlay/. "$dest/"
bash -n "$dest/79-beacon-alias"
test -x "$dest/79-beacon-alias"
