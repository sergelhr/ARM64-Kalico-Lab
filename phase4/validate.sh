#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase3/validate.sh "${1:-}"
for script in phase4/overlay/40-generation phase4/overlay/files/*.sh; do bash -n "$script"; done
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase4/tests -v
if [[ "${1:-}" == --upstream ]]; then
    source phase1/overlay/files/versions.env
    source phase2/overlay/files/configurator.env
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    root=$PWD
    assets=$root/phase4/overlay/files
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
    python3 "$assets/patch_phase4.py" "$tmp/configurator"
    python3 "$assets/prepare_phase4.py" "$tmp/configurator" "$assets"
    git -C "$tmp/configurator" diff --check
    (cd "$tmp/configurator/src"; CI=true pnpm install --frozen-lockfile)
    output=${PHASE4_REVIEW_OUTPUT:-$tmp/review}
    mkdir -p "$output"
    bash "$assets/phase4_generate.sh" "$tmp/configurator" "$tmp/kalico" "$output" "$assets" "$(command -v python3)"
fi
