#!/usr/bin/env bash
# Assemble Phase 6 using the inherited Phase 5 generation and guard logic.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
bash phase5/assemble-overlay.sh "$dest"
cp -a phase6/overlay/. "$dest/"
for script in "$dest/60-host-fixes" "$dest/65-beacon-screen"; do bash -n "$script"; done
cmp phase6/overlay/files/99-ratos-kalico-vcio.rules "$dest/files/99-ratos-kalico-vcio.rules"
