#!/usr/bin/env bash
# Install dedicated unprivileged worker without rebuilding or accessing hardware.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
manifest=/etc/ratos-kalico-build
helpers=/usr/local/share/ratos-kalico-controls
units=/etc/systemd/system
socket=ratos-kalico-identify.socket
instance=ratos-kalico-identify@.service
[[ $(id -un) == pi && $(dpkg --print-architecture) == arm64 ]]
grep -Fxq 'STAGE=consolidated-arm64-commissioning' "$manifest"
if [[ ${1:-} != --during-install ]]; then
    grep -Fxq 'MCU_FLASHING=wizard-usb-o2s-armed-dfu-manta' "$manifest"
    # Never replace helpers during an active firmware transaction.
    if systemctl list-units --no-legend --state=active 'ratos-kalico-o2s@*.service' | grep -q 'ratos-kalico-o2s@'; then
        echo 'A firmware transaction is active; wait until it completes.' >&2; exit 1
    fi
fi
[[ -d "$helpers" && ! -L "$helpers" && -f "$helpers/usb_toolboard.py" && ! -L "$helpers/usb_toolboard.py" ]]
[[ -f "$helpers/o2s-broker.py" && -f /usr/local/lib/ratos-kalico/firmware_identify.py ]]
for f in "$units/$socket" "$units/$instance" "$helpers/identify-worker.py"; do
    [[ ! -e "$f" && ! -L "$f" ]] || { echo "Worker already installed or unexpected file: $f"; exit 1; }
done
# The worker deliberately mounts /home read-only. Prebuild Kalico's native
# CFFI library as pi, before activation, without instantiating any MCU.
[[ $(git -C /home/pi/klipper rev-parse HEAD) == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
[[ $(systemctl show -p ActiveState --value klipper.service) == inactive ]] || {
    echo 'Stop Klipper explicitly before preparing the native C helper.' >&2; exit 1;
}
(
    cd /home/pi/klipper
    PYTHONDONTWRITEBYTECODE=1 /home/pi/klippy-env/bin/python - <<'PY_NATIVE'
from klippy import compat
compat.install()
from klippy import chelper
chelper.get_ffi()
print("Kalico C helper OK")
PY_NATIVE
)
backup=$(mktemp -d /home/pi/ratos-identify-backup.XXXXXXXX)
cp "$helpers/usb_toolboard.py" "$backup"
rollback() {
    rc=$?
    trap - EXIT
    if (( rc != 0 )); then
        sudo systemctl disable --now "$socket" || true
        sudo rm -f "$units/$socket" "$units/$instance" "$helpers/identify-worker.py"
        sudo install -o root -g root -m 0644 "$backup/usb_toolboard.py" "$helpers/usb_toolboard.py"
        sudo systemctl daemon-reload || true
        echo "Identity repair failed; previous helper retained. Backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
sudo install -d -o root -g pi -m 0750 /run/ratos-kalico-flash
sudo install -o root -g root -m 0644 "$here/identify-worker.py" "$helpers/identify-worker.py"
sudo install -o root -g root -m 0644 "$here/$socket" "$units/$socket"
sudo install -o root -g root -m 0644 "$here/$instance" "$units/$instance"
sudo systemctl daemon-reload
sudo systemctl enable --now "$socket"
systemctl is-active "$socket"
sudo /usr/bin/python3 "$here/smoke-identify.py"
sudo install -o root -g root -m 0644 "$here/usb_toolboard.py" "$helpers/usb_toolboard.py"
echo "Read-only identity worker installed. Backup: $backup. No MCU operation performed."
