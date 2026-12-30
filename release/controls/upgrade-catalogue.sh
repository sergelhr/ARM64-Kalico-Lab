#!/usr/bin/env bash
# Existing direct USB menu -> pinned full catalogue. No flash, MCU reset or Klipper control.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=/home/pi/ratos-configurator
app=$repo/src
service=ratos-configurator
manifest=/etc/ratos-kalico-build
helpers=/usr/local/share/ratos-kalico-controls
socket=ratos-kalico-o2s.socket
identity=ratos-kalico-identify.socket
rules=/etc/udev/rules.d/99-ratos-kalico-catalogue.rules
broker_drop=/etc/systemd/system/ratos-kalico-o2s@.service.d/90-catalogue.conf
worker_drop=/etc/systemd/system/ratos-kalico-identify@.service.d/90-catalogue.conf
[[ $(id -un) == pi && $(dpkg --print-architecture) == arm64 ]]
grep -Fxq 'STAGE=consolidated-arm64-commissioning' "$manifest"
if grep -Fxq 'MCU_FLASHING=wizard-catalogue-stm32-direct' "$manifest"; then
    systemctl is-active "$socket" "$identity" "$service"
    echo 'Catalogue already installed'; exit 0
fi
grep -Fxq 'MCU_FLASHING=wizard-direct-usb-manta-o2s' "$manifest" || {
    echo 'First install the two-board direct controls with upgrade-both.sh (or upgrade-usb.sh for earlier controls).' >&2; exit 1;
}
grep -Fxq 'CONFIGURATION_SAVE=persistent-candidate-only' "$manifest"
[[ $(git -C "$repo" rev-parse HEAD) == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ $(git -C /home/pi/klipper rev-parse HEAD) == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
for property in PrivateDevices NoNewPrivileges; do
    [[ $(systemctl show -p "$property" --value "$service") == yes ]]
done
[[ $(systemctl show -p ProtectSystem --value "$service") == strict ]]
[[ -s "$app/build/BUILD_ID" && ! -L "$app/build" && -d "$app/node_modules" ]]
systemctl is-active "$socket" "$identity"
[[ ! -S /run/ratos-kalico-flash/control.sock ]]
busy() {
    systemctl list-units 'ratos-kalico-o2s@*.service' 'ratos-kalico-identify@*.service' --state=activating,active --no-legend |
        grep -q 'ratos-kalico-.*@'
}
if busy; then echo 'Wait until firmware operations finish'; exit 1; fi
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 2 * 1024 * 1024 * 1024 )) || { echo 'Need 2 GiB free for UI backup and rebuild'; exit 1; }
backup=$(mktemp -d /home/pi/ratos-catalogue-backup.XXXXXXXX)
paths=(src/components/setup-steps/mcu/flash.tsx src/server/helpers/ratos-kalico-firmware.ts src/app/wizard/page.tsx)
new_source=src/helpers/ratos-kalico-catalogue.ts
new_helpers=(catalogue.py catalogue_usb.py catalogue-compile.py catalogue-identify.py catalogue-identify-worker.py catalogue-broker.py firmware-catalogue.json)
for rel in "${paths[@]}"; do
    mkdir -p "$backup/$(dirname "$rel")"
    cp -a "$repo/$rel" "$backup/$rel"
done
cp "$manifest" "$backup/manifest"
cp "$helpers/flash_policy.py" "$backup/flash_policy.py"
for path in "$repo/$new_source" "$rules" "$broker_drop" "$worker_drop"; do
    [[ ! -e "$path" && ! -L "$path" ]]
done
for f in "${new_helpers[@]}"; do [[ ! -e "$helpers/$f" && ! -L "$helpers/$f" ]]; done
# Regeneration from Git objects checks every definition/config hash; no
# dependency on a writable copy of the upstream firmware.config.
python3 "$here/generate-catalogue.py" "$repo" > "$backup/regenerated.json"
cmp "$backup/regenerated.json" "$here/firmware-catalogue.json"
python3 "$here/catalogue-rules.py" > "$backup/catalogue.rules"
moved=0
installed=0
rollback() {
    rc=$?
    trap - EXIT
    if (( rc != 0 )); then
        sudo systemctl stop "$service" || true
        for rel in "${paths[@]}"; do cp -a "$backup/$rel" "$repo/$rel"; done
        rm -f "$repo/$new_source"
        if (( moved )); then
            [[ ! -d "$app/build" ]] || mv "$app/build" "$backup/failed-build"
            mv "$backup/build" "$app/build"
        fi
        if (( installed )); then
            sudo systemctl stop "$socket" "$identity" || true
            sudo rm -f "$broker_drop" "$worker_drop" "$rules"
            for f in "${new_helpers[@]}"; do sudo rm -f "$helpers/$f"; done
            sudo install -o root -g root -m 0644 "$backup/flash_policy.py" "$helpers/flash_policy.py"
            sudo systemctl daemon-reload || true
            sudo udevadm control --reload-rules || true
        fi
        sudo install -m 0644 "$backup/manifest" "$manifest"
        sudo systemctl start "$identity" "$socket" "$service" || true
        echo "Previous Configurator restored; backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
sudo systemctl stop "$service"
python3 "$here/patch-catalogue.py" "$repo"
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
sudo systemctl stop "$socket" "$identity"
if busy; then echo 'Firmware operation active; refusing helper replacement'; exit 1; fi
installed=1
for f in "${new_helpers[@]}"; do
    mode=0644; [[ "$f" != catalogue-compile.py ]] || mode=0755
    sudo install -o root -g root -m "$mode" "$here/$f" "$helpers/$f"
done
sudo install -o root -g root -m 0644 "$here/arm-flash.py" "$helpers/flash_policy.py"
sudo install -o root -g root -m 0644 "$backup/catalogue.rules" "$rules"
sudo install -d -o root -g root -m 0755 "$(dirname "$broker_drop")" "$(dirname "$worker_drop")"
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 -I /usr/local/share/ratos-kalico-controls/catalogue-broker.py\n' |
    sudo tee "$broker_drop" >/dev/null
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 -I /usr/local/share/ratos-kalico-controls/catalogue-identify-worker.py\n' |
    sudo tee "$worker_drop" >/dev/null
sudo systemctl daemon-reload
sudo udevadm control --reload-rules
sudo systemctl start "$identity" "$socket"
sudo /usr/bin/python3 "$here/smoke-identify.py"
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
python3 "$here/smoke-catalogue.py" "$url"
sudo sed -i 's/^MCU_FLASHING=.*/MCU_FLASHING=wizard-catalogue-stm32-direct/;s/^MCU_FIRMWARE_MENU=.*/MCU_FIRMWARE_MENU=pinned-all-ratos-catalogue/' "$manifest"
echo "Full pinned RatOS catalogue installed. Backup: $backup. Existing USB aliases reload on next device enumeration."
