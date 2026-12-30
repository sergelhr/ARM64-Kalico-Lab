#!/usr/bin/env bash
# Install only root-owned report tools; do not touch devices.
set -Eeuo pipefail
[[ $EUID -eq 0 ]]
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
install -d -o root -g root -m 0755 /usr/local/lib/ratos-kalico /var/lib/ratos-kalico-firmware-review
install -o root -g root -m 0644 "$here/firmware_identify.py" /usr/local/lib/ratos-kalico/firmware_identify.py
install -o root -g root -m 0755 "$here/ratos-kalico-firmware-review" /usr/local/sbin/ratos-kalico-firmware-review
