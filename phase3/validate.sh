#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase2/validate.sh "${1:-}"
bash -n phase3/overlay/30-compatibility
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase3/tests -v
if [[ "${1:-}" == --upstream ]]; then
    source phase1/overlay/files/versions.env
    source phase2/overlay/files/configurator.env
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    fetch_pin() {
        local dest=$1 repo=$2 pin=$3
        git init -q "$dest"
        git -C "$dest" remote add origin "$repo"
        git -C "$dest" fetch --depth=1 origin "$pin"
        git -C "$dest" checkout --detach FETCH_HEAD
        [[ "$(git -C "$dest" rev-parse HEAD)" == "$pin" ]]
    }
    fetch_pin "$tmp/configurator" "$CONFIGURATOR_REPO" "$CONFIGURATOR_COMMIT"
    fetch_pin "$tmp/kalico" "$KALICO_REPO" "$KALICO_COMMIT"
    python3 phase3/overlay/files/patch_compatibility.py "$tmp/configurator"
    git -C "$tmp/configurator" diff --check
    PYTHONDONTWRITEBYTECODE=1 python3 phase3/overlay/files/check_compatibility.py "$tmp/configurator" "$tmp/kalico"
fi
