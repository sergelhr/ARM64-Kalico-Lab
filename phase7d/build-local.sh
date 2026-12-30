#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Intended only for the owner's dedicated Ubuntu build VM.
set -Eeuo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
raw=0
if [[ "${1:-}" == --raw ]]; then raw=1; shift; fi
if [[ $# -ne 2 ]]; then
    echo "Usage: $0 [--raw] ORIGINAL_MAINSAILOS_IMAGE NEW_EMPTY_WORKDIR" >&2
    exit 2
fi
input=$(realpath -e "$1")
work=$(realpath -m "$2")
[[ -f "$input" && -s "$input" ]]
[[ "$work" != / && "$work" != "$repo" && "$work" != "$HOME" ]]
mkdir -p "$work"
[[ -z "$(ls -A "$work")" ]] || { echo "Use a new empty workspace: $work" >&2; exit 1; }
source "$repo/phase1/overlay/files/versions.env"
if (( raw )); then
    [[ "$input" == *.img ]]
    echo "WARNING: original raw input is not hash-verified; never use a customized image." >&2
else
    [[ "$input" == *.xz ]]
    actual=$(sha256sum "$input" | cut -d' ' -f1)
    [[ "$actual" == "$MAINSAILOS_IMAGE_SHA256" ]] || { echo "Input SHA-256 mismatch" >&2; exit 1; }
fi
available=$(df -B1 --output=avail "$work" | tail -n 1)
(( available >= 35 * 1024 * 1024 * 1024 )) || { echo "At least 35 GiB free required" >&2; exit 1; }
bash "$repo/phase7d/validate.sh"
if (( raw )); then
    cp --reflink=auto --sparse=always "$input" "$work/input.img"
else
    xz -T2 -dc "$input" > "$work/input.img"
fi
bash "$repo/phase7d/assemble-overlay.sh" "$work/scripts"
# No Actions, no artifacts, no access to the printer. Reuse local Docker image.
sudo docker run --rm --privileged -v /dev:/dev \
    -v "$work:/CustoPiZer/workspace" \
    -v "$repo/phase2/custopizer.conf:/CustoPiZer/config.local:ro" \
    ghcr.io/octoprint/custopizer:main 2>&1 | tee "$work/build.log"
# The docker exit status is propagated by pipefail; require explicit final marker.
grep -Fq 'Phase 7D host-only remaining runtime review complete' "$work/build.log"
test -s "$work/output.img"
(cd "$work" && sha256sum output.img > output.img.sha256)
echo "Build complete: $work/output.img"
