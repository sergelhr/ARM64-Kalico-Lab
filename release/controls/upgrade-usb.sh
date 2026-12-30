#!/usr/bin/env bash
# Upgrade either older controls menu; no full image rebuild or hardware action at install.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=/home/pi/ratos-configurator
app=$repo/src
service=ratos-configurator
manifest=/etc/ratos-kalico-build
helpers=/usr/local/share/ratos-kalico-controls
arm=/usr/local/sbin/ratos-kalico-arm-flash
socket=ratos-kalico-o2s.socket
instance=ratos-kalico-o2s@.service
units=/etc/systemd/system
[[ $(id -un) == pi && $(dpkg --print-architecture) == arm64 ]]
grep -Fxq 'STAGE=consolidated-arm64-commissioning' "$manifest"
if grep -Fxq 'MCU_FLASHING=wizard-usb-o2s-armed-dfu-manta' "$manifest"; then
    exec bash "$here/upgrade-both.sh"
fi
if grep -Fxq 'MCU_FLASHING=wizard-direct-usb-manta-o2s' "$manifest"; then
    systemctl is-active "$socket"
    echo 'Direct USB controls already installed'; exit 0
fi
grep -Eq '^MCU_FLASHING=(explicit-armed-dfu-only|explicit-armed-usb-o2s-dfu-manta)$' "$manifest"
grep -Fxq 'CONFIGURATION_SAVE=persistent-candidate-only' "$manifest"
[[ $(git -C "$repo" rev-parse HEAD) == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ $(git -C /home/pi/klipper rev-parse HEAD) == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
for property in PrivateDevices NoNewPrivileges; do
    [[ $(systemctl show -p "$property" --value "$service") == yes ]]
done
[[ $(systemctl show -p ProtectSystem --value "$service") == strict ]]
[[ -s "$app/build/BUILD_ID" && ! -L "$app/build" && -d "$app/node_modules" ]]
[[ -f "$arm" && ! -L "$arm" && -d "$helpers" && ! -L "$helpers" ]]
[[ -f /usr/local/lib/ratos-kalico/firmware_identify.py ]]
[[ ! -S /run/ratos-kalico-flash/control.sock ]]
for path in "$helpers/o2s-broker.py" "$helpers/flash_policy.py" "$units/$socket" "$units/$instance"; do
    [[ ! -e "$path" && ! -L "$path" ]]
done
for f in "$units/ratos-kalico-identify.socket" "$units/ratos-kalico-identify@.service" "$helpers/identify-worker.py"; do
    [[ ! -e "$f" && ! -L "$f" ]]
done
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 2 * 1024 * 1024 * 1024 )) || { echo 'Need 2 GiB free for UI backup and rebuild'; exit 1; }
backup=$(mktemp -d /home/pi/ratos-usb-direct-backup.XXXXXXXX)
paths=(src/server/trpc.ts src/server/routers/mcu.ts src/components/setup-steps/mcu/flash.tsx src/server/helpers/ratos-kalico-firmware.ts src/app/wizard/page.tsx)
for rel in "${paths[@]}"; do
    mkdir -p "$backup/$(dirname "$rel")"
    cp -a "$repo/$rel" "$backup/$rel"
done
cp "$manifest" "$backup/manifest"
cp "$arm" "$backup/arm-flash.py"
if [[ -f "$helpers/usb_toolboard.py" && ! -L "$helpers/usb_toolboard.py" ]]; then
    cp "$helpers/usb_toolboard.py" "$backup/usb_toolboard.py"
fi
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
            sudo systemctl disable --now "$socket" || true
            sudo systemctl disable --now ratos-kalico-identify.socket || true
            sudo rm -f "$units/ratos-kalico-identify.socket" "$units/ratos-kalico-identify@.service" "$helpers/identify-worker.py"
            sudo rm -f "$units/$socket" "$units/$instance" "$helpers/o2s-broker.py" "$helpers/flash_policy.py"
            sudo systemctl daemon-reload || true
            sudo install -o root -g root -m 0755 "$backup/arm-flash.py" "$arm"
            if [[ -f "$backup/usb_toolboard.py" ]]; then
                sudo install -o root -g root -m 0644 "$backup/usb_toolboard.py" "$helpers/usb_toolboard.py"
            else
                sudo rm -f "$helpers/usb_toolboard.py"
            fi
        fi
        sudo install -m 0644 "$backup/manifest" "$manifest"
        sudo systemctl start "$service" || true
        echo "Previous Configurator restored; backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
sudo systemctl stop "$service"
python3 "$here/patch-direct.py" "$repo"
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
installed=1
sudo install -o root -g root -m 0644 "$here/usb_toolboard.py" "$helpers/usb_toolboard.py"
sudo install -o root -g root -m 0644 "$here/arm-flash.py" "$helpers/flash_policy.py"
sudo install -o root -g root -m 0755 "$here/arm-flash.py" "$arm"
sudo install -o root -g root -m 0644 "$here/o2s-broker.py" "$helpers/o2s-broker.py"
sudo install -o root -g root -m 0644 "$here/$socket" "$units/$socket"
sudo install -o root -g root -m 0644 "$here/$instance" "$units/$instance"
sudo install -d -o root -g pi -m 0750 /run/ratos-kalico-flash
sudo systemctl daemon-reload
bash "$here/repair-identify.sh" --during-install
sudo systemctl enable --now "$socket"
systemctl is-active "$socket"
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
