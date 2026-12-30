#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase4/validate.sh "${1:-}"
for script in phase5/assemble-overlay.sh phase5/overlay/50-hardware-review phase5/overlay/files/phase5_generate.sh; do bash -n "$script"; done
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase5/tests -v
if [[ "${1:-}" == --upstream ]]; then
    source phase1/overlay/files/versions.env
    source phase2/overlay/files/configurator.env
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    root=$PWD
    assets=$root/phase5/overlay/files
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
    python3 phase2/overlay/files/patch_configurator.py "$tmp/configurator"
    python3 phase3/overlay/files/patch_compatibility.py "$tmp/configurator"
    python3 phase4/overlay/files/patch_phase4.py "$tmp/configurator"
    python3 "$assets/patch_phase5.py" "$tmp/configurator"
    cp "$assets/phase5-review.test.ts" "$tmp/configurator/src/__tests__/"
    git -C "$tmp/configurator" diff --check
    (cd "$tmp/configurator/src"; CI=true pnpm install --frozen-lockfile)
    output=${PHASE5_REVIEW_OUTPUT:-$tmp/review}
    mkdir -p "$output"
    bash "$assets/phase5_generate.sh" "$tmp/configurator" "$tmp/kalico" "$output" "$assets" "$(command -v python3)"
fi
