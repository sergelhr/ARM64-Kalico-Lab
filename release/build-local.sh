#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Intended only for the owner's dedicated Ubuntu build VM.
set -Eeuo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
raw=0
profile=vcore
while [[ $# -gt 0 ]]; do
    case "$1" in
        --raw) raw=1; shift;;
        --printer) profile=${2:?Expected vcore or voron}; shift 2;;
        --*) echo "Unknown option: $1" >&2; exit 2;;
        *) break;;
    esac
done
case "$profile" in vcore|voron) ;; *) echo 'Expected vcore or voron' >&2; exit 2;; esac
if [[ $# -ne 2 ]]; then
    echo "Usage: $0 [--raw] [--printer vcore|voron] ORIGINAL_MAINSAILOS_IMAGE NEW_EMPTY_WORKDIR" >&2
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
bash "$repo/release/validate.sh"
if (( raw )); then
    cp --reflink=auto --sparse=always "$input" "$work/input.img"
else
    xz -T2 -dc "$input" > "$work/input.img"
fi
bash "$repo/release/assemble-overlay.sh" "$work/scripts" "$profile"
# No Actions, no artifacts, no access to the printer. Reuse local Docker image.
sudo docker run --rm --privileged -v /dev:/dev \
    -v "$work:/CustoPiZer/workspace" \
    -v "$repo/phase2/custopizer.conf:/CustoPiZer/config.local:ro" \
    ghcr.io/octoprint/custopizer:main 2>&1 | tee "$work/build.log"
# The docker exit status is propagated by pipefail; require explicit final marker.
grep -Fq 'Consolidated ARM64 commissioning overlay complete' "$work/build.log"
grep -Fq "Phase 10 native XY ARM64 overlay complete" "$work/build.log"
grep -Fq "Phase 10C printer identity overlay complete" "$work/build.log"
grep -Fq "Phase 10D Z-hop and configured boot overlay complete" "$work/build.log"
grep -Fq "Phase 10E Configurator navigation overlay complete" "$work/build.log"
grep -Fq 'Phase 10E user-space system updates complete' "$work/build.log"
grep -Fq 'Phase 10E pinned Mainsail and Sonar updates complete' "$work/build.log"
grep -Fq 'Phase 10E managed Kalico Update Manager complete' "$work/build.log"
grep -Fq 'Phase 11 private preview overlay complete' "$work/build.log"
grep -Fq 'Phase 11.2 network and migration overlay complete' "$work/build.log"
test -s "$work/output.img"
(cd "$work" && sha256sum output.img > output.img.sha256)
echo "Build complete: $work/output.img"
