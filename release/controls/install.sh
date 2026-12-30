#!/usr/bin/env bash
# Run as pi on the already booted consolidated image. No full image rebuild.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=/home/pi/ratos-configurator
app=$repo/src
prefix=/opt/ratos-kalico-node-v22.24.0
service=ratos-configurator
manifest=/etc/ratos-kalico-build
helpers=/usr/local/share/ratos-kalico-controls
arm=/usr/local/sbin/ratos-kalico-arm-flash
socket=ratos-kalico-o2s.socket
instance=ratos-kalico-o2s@.service
units=/etc/systemd/system
[[ "$(id -un)" == pi && "$(dpkg --print-architecture)" == arm64 ]]
grep -Fxq 'STAGE=consolidated-arm64-commissioning' "$manifest"
grep -Fxq 'CONFIGURATOR_STATUS=preview-only' "$manifest"
if grep -Fxq 'CONFIGURATION_SAVE=persistent-candidate-only' "$manifest"; then
    echo 'Controls already installed'; exit 0
fi
grep -Fxq 'MCU_FLASHING=blocked' "$manifest"
[[ "$(git -C "$repo" rev-parse HEAD)" == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ "$(git -C /home/pi/klipper rev-parse HEAD)" == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
[[ "$(systemctl show -p PrivateDevices --value "$service")" == yes ]]
[[ "$(systemctl show -p NoNewPrivileges --value "$service")" == yes ]]
[[ "$(systemctl show -p ProtectSystem --value "$service")" == strict ]]
[[ -s "$app/build/BUILD_ID" && ! -L "$app/build" && -d "$app/node_modules" ]]
[[ ! -e "$helpers" && ! -L "$helpers" && ! -e "$arm" && ! -L "$arm" ]]
[[ ! -e "$units/$socket" && ! -L "$units/$socket" && ! -e "$units/$instance" && ! -L "$units/$instance" ]]
for f in "$units/ratos-kalico-identify.socket" "$units/ratos-kalico-identify@.service" "$helpers/identify-worker.py"; do
    [[ ! -e "$f" && ! -L "$f" ]]
done
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 4 * 1024 * 1024 * 1024 )) || { echo 'Need 4 GiB free for compiler tools and backup'; exit 1; }
# Tool installation does not intentionally start, stop or restart Klipper.
if ! command -v make >/dev/null || ! command -v gcc >/dev/null || ! command -v arm-none-eabi-gcc >/dev/null || ! command -v arm-none-eabi-objcopy >/dev/null || ! command -v dfu-util >/dev/null || ! dpkg-query -W -f='${Status}' libnewlib-arm-none-eabi 2>/dev/null | grep -Fxq 'install ok installed'; then
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends make gcc gcc-arm-none-eabi binutils-arm-none-eabi libnewlib-arm-none-eabi dfu-util
fi
backup=$(mktemp -d /home/pi/ratos-controls-backup.XXXXXXXX)
paths=(src/server/trpc.ts src/server/routers/printer.ts src/server/routers/mcu.ts src/components/setup-steps/wizard-complete.tsx src/components/setup-steps/mcu/flash.tsx src/components/setup-steps/index.tsx src/app/wizard/page.tsx)
new=(src/server/helpers/ratos-kalico-save.ts src/server/helpers/ratos-kalico-firmware.ts)
for rel in "${paths[@]}"; do
    mkdir -p "$backup/$(dirname "$rel")"
    cp -a "$repo/$rel" "$backup/$rel"
done
for rel in "${new[@]}"; do [[ ! -e "$repo/$rel" && ! -L "$repo/$rel" ]]; done
cp "$manifest" "$backup/manifest"
moved=0
installed=0
rollback() {
    rc=$?
    trap - EXIT
    if (( rc != 0 )); then
        sudo systemctl stop "$service" || true
        for rel in "${paths[@]}"; do cp -a "$backup/$rel" "$repo/$rel"; done
        for rel in "${new[@]}"; do rm -f -- "$repo/$rel"; done
        if (( moved )); then
            [[ ! -d "$app/build" ]] || mv "$app/build" "$backup/failed-build"
            mv "$backup/build" "$app/build"
        fi
        if (( installed )); then
            sudo systemctl disable --now "$socket" || true
            sudo systemctl disable --now ratos-kalico-identify.socket || true
            sudo rm -f "$units/ratos-kalico-identify.socket" "$units/ratos-kalico-identify@.service" "$helpers/identify-worker.py"
            sudo rm -f "$units/$socket" "$units/$instance"
            sudo systemctl daemon-reload || true
            sudo rm -f "$helpers/o2s-broker.py" "$helpers/flash_policy.py"
            sudo rm -f -- "$helpers/compile-firmware.sh" "$helpers/firmware-check.py" "$helpers/usb_toolboard.py" "$arm"
            sudo rmdir "$helpers" || true
        fi
        sudo install -m 0644 "$backup/manifest" "$manifest"
        sudo systemctl start "$service" || true
        echo "Repair failed. Previous Configurator restored; backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
sudo systemctl stop "$service"
python3 "$here/patch.py" "$repo"
python3 "$here/patch-direct.py" "$repo"
python3 "$here/patch-both.py" "$repo"
mv "$app/build" "$backup/build"
moved=1
cd "$app"
set -a
source /etc/ratos-kalico-configurator.env
set +a
export PATH="$prefix/bin:/usr/local/bin:/usr/bin:/bin"
[[ "$(node --version)" == v22.24.0 && "$(pnpm --version)" == 9.14.2 ]]
NODE_OPTIONS=--max-old-space-size=4096 NEXT_TELEMETRY_DISABLED=1 pnpm build
test -s build/BUILD_ID
mkdir -p build/cache
installed=1
sudo install -d -o root -g root -m 0755 "$helpers"
sudo install -o root -g root -m 0755 "$here/compile-firmware.sh" "$helpers/compile-firmware.sh"
sudo install -o root -g root -m 0644 "$here/firmware-check.py" "$helpers/firmware-check.py"
sudo install -o root -g root -m 0644 "$here/usb_toolboard.py" "$helpers/usb_toolboard.py"
sudo install -o root -g root -m 0755 "$here/arm-flash.py" "$arm"
sudo install -o root -g root -m 0644 "$here/arm-flash.py" "$helpers/flash_policy.py"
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
sudo sed -i 's/^MCU_FLASHING=blocked$/MCU_FLASHING=wizard-direct-usb-manta-o2s/' "$manifest"
printf '%s\n' 'CONFIGURATION_SAVE=persistent-candidate-only' 'MCU_FIRMWARE_MENU=direct-manta-o2s-identify-compile-flash' | sudo tee -a "$manifest" >/dev/null
echo "Configurator controls installed. Backup: $backup"
echo "Reload /configure/wizard. No live config change, MCU flash or Klipper restart."
