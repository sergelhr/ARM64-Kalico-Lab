#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7d/validate.sh
for f in phase7e/*.sh phase7e/overlay/78-firmware-review phase7e/overlay/files/*.sh phase7e/overlay/files/ratos-kalico-firmware-review; do bash -n "$f"; done
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash phase7e/assemble-overlay.sh "$tmp"
grep -Fx 'PrivateDevices=yes' "$tmp/files/ratos-configurator.service"
grep -Fq 'ExecStart=/opt/ratos-kalico-node-v22.24.0/bin/node' "$tmp/files/ratos-configurator.service"
grep -Fq 'mcu.firmwareReview' "$tmp/files/smoke_configurator.sh"
# All independent image steps invoking Node or Next must supply the pinned PATH.
for stage in 20-configurator 30-compatibility 40-generation 50-hardware-review; do
    grep -Fq 'as_pi() { runuser -u pi -- env HOME=/home/pi PATH="/opt/ratos-kalico-node-v22.24.0/bin:$PATH" "$@"; }' "$tmp/$stage"
done
grep -Fx 'node_bin="/opt/ratos-kalico-node-v22.24.0/bin/node"' "$tmp/files/smoke_configurator.sh"
grep -Fq '"$node_bin" node_modules/next/dist/bin/next start' "$tmp/files/smoke_configurator.sh"

cmp "$tmp/files/patch_firmware_review.py" phase7e/overlay/files/patch_firmware_review.py
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase7e/tests -v
echo 'Phase 7E static validation passed; actual Node build, MCU identification and cross compilation still require target/VM tests.'
