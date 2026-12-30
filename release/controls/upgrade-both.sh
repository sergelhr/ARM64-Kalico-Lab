#!/usr/bin/env bash
# Existing direct Orbitool installation -> direct Manta + Orbitool.
# No hardware operation; retain the working identify socket/service.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=/home/pi/ratos-configurator
app=$repo/src
service=ratos-configurator
manifest=/etc/ratos-kalico-build
helpers=/usr/local/share/ratos-kalico-controls
socket=ratos-kalico-o2s.socket
[[ $(id -un) == pi && $(dpkg --print-architecture) == arm64 ]]
grep -Fxq 'STAGE=consolidated-arm64-commissioning' "$manifest"
if grep -Fxq 'MCU_FLASHING=wizard-direct-usb-manta-o2s' "$manifest"; then
    systemctl is-active "$socket"
    echo 'Direct USB controls already installed'; exit 0
fi
grep -Fxq 'MCU_FLASHING=wizard-usb-o2s-armed-dfu-manta' "$manifest"
grep -Fxq 'CONFIGURATION_SAVE=persistent-candidate-only' "$manifest"
[[ $(git -C "$repo" rev-parse HEAD) == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ $(git -C /home/pi/klipper rev-parse HEAD) == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
for property in PrivateDevices NoNewPrivileges; do
    [[ $(systemctl show -p "$property" --value "$service") == yes ]]
done
[[ $(systemctl show -p ProtectSystem --value "$service") == strict ]]
[[ -s "$app/build/BUILD_ID" && ! -L "$app/build" && -d "$app/node_modules" ]]
systemctl is-active "$socket" ratos-kalico-identify.socket
[[ ! -S /run/ratos-kalico-flash/control.sock ]]
# The upgrade does not manage Klipper. Avoid an in-flight firmware operation.
if systemctl list-units 'ratos-kalico-o2s@*.service' --state=activating,active --no-legend | grep -q 'ratos-kalico-o2s@'; then
    echo 'Wait until firmware operations finish'; exit 1
fi
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 2 * 1024 * 1024 * 1024 )) || { echo 'Need 2 GiB free for UI backup and rebuild'; exit 1; }
backup=$(mktemp -d /home/pi/ratos-direct-both-backup.XXXXXXXX)
paths=(src/server/routers/mcu.ts src/components/setup-steps/mcu/flash.tsx src/server/helpers/ratos-kalico-firmware.ts src/app/wizard/page.tsx)
for rel in "${paths[@]}"; do
    mkdir -p "$backup/$(dirname "$rel")"
    cp -a "$repo/$rel" "$backup/$rel"
done
cp "$manifest" "$backup/manifest"
for f in o2s-broker.py usb_toolboard.py; do
    [[ -f "$helpers/$f" && ! -L "$helpers/$f" ]]
    cp "$helpers/$f" "$backup/$f"
done
moved=0
installed=0
rollback() {
    rc=$?
    trap - EXIT
    if (( rc != 0 )); then
        sudo systemctl stop "$service" || true
        for rel in "${paths[@]}"; do cp -a "$backup/$rel" "$repo/$rel"; done
        if (( moved )); then
            [[ ! -d "$app/build" ]] || mv "$app/build" "$backup/failed-build"
            mv "$backup/build" "$app/build"
        fi
        if (( installed )); then
            for f in o2s-broker.py usb_toolboard.py; do
                sudo install -o root -g root -m 0644 "$backup/$f" "$helpers/$f"
            done
        fi
        sudo install -m 0644 "$backup/manifest" "$manifest"
        sudo systemctl start "$socket" "$service" || true
        echo "Previous Configurator restored; backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
sudo systemctl stop "$service"
python3 "$here/patch-both.py" "$repo"
mv "$app/build" "$backup/build"
moved=1
cd "$app"
set -a
source /etc/ratos-kalico-configurator.env
set +a
export PATH="/opt/ratos-kalico-node-v22.24.0/bin:/usr/local/bin:/usr/bin:/bin"
[[ $(node --version) == v22.24.0 && $(pnpm --version) == 9.14.2 ]]
NODE_OPTIONS=--max-old-space-size=4096 NEXT_TELEMETRY_DISABLED=1 pnpm build
test -s build/BUILD_ID
mkdir -p build/cache
# Stop accepting requests during helper replacement, without touching Klipper.
sudo systemctl stop "$socket"
if systemctl list-units 'ratos-kalico-o2s@*.service' --state=activating,active --no-legend | grep -q 'ratos-kalico-o2s@'; then
    echo 'Firmware operation active; refusing helper replacement'; exit 1
fi
installed=1
for f in o2s-broker.py usb_toolboard.py; do
    sudo install -o root -g root -m 0644 "$here/$f" "$helpers/$f"
done
sudo systemctl start "$socket"
sudo systemctl start "$service"
url=http://127.0.0.1:3000/configure
for i in $(seq 1 60); do
    if curl -fsS --max-time 5 "$url/wizard" >/dev/null; then break; fi
    sleep 2
done
curl -fsS --max-time 20 "$url/wizard" >/dev/null
python3 "$here/smoke.py" "$url"
python3 "$here/smoke-usb.py" "$url"
python3 "$here/smoke-direct.py" "$url"
sudo sed -i 's/^MCU_FLASHING=.*/MCU_FLASHING=wizard-direct-usb-manta-o2s/;s/^MCU_FIRMWARE_MENU=.*/MCU_FIRMWARE_MENU=direct-manta-o2s-identify-compile-flash/' "$manifest"
echo "Direct Manta and Orbitool USB controls installed. Backup: $backup. Reload /configure/wizard."
