#!/usr/bin/env bash
# Incremental install on existing preview CM5, no image rebuild or MCU action.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
files=$here/overlay/files
repo=/home/pi/ratos-configurator
app=$repo/src
prefix=/opt/ratos-kalico-node-v22.24.0
service=ratos-configurator
drop=/etc/systemd/system/ratos-configurator.service.d/70-ratos-kalico-node22.conf
[[ "$(id -un)" == pi && "$(dpkg --print-architecture)" == arm64 ]]
grep -Eq '^STAGE=phase7(c-beacon-homing|d-remaining-runtime)-review$' /etc/ratos-kalico-build
grep -Fxq 'CONFIGURATOR_STATUS=preview-only' /etc/ratos-kalico-build
[[ "$(git -C "$repo" rev-parse HEAD)" == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ "$(git -C /home/pi/klipper rev-parse HEAD)" == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
for cfg in /home/pi/printer_data/config/printer.cfg /var/lib/ratos-kalico-preview/config/printer.cfg /var/lib/ratos-kalico-preview/config/RatOS.cfg; do
    [[ ! -e "$cfg" && ! -L "$cfg" ]]
done
[[ ! -e "$drop" && ! -L "$drop" ]]
[[ -s "$app/build/BUILD_ID" && ! -L "$app/build" && -d "$app/node_modules" ]]
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 3 * 1024 * 1024 * 1024 )) || { echo 'Need 3 GiB free on the CM5'; exit 1; }
backup=$(mktemp -d /home/pi/ratos-7e-backup.XXXXXXXX)
paths=(src/server/trpc.ts src/server/routers/mcu.ts src/components/setup-steps/mcu/flash.tsx src/components/setup-steps/mcu-preparation.tsx src/components/setup-steps/index.tsx)
for rel in "${paths[@]}"; do
    mkdir -p "$backup/$(dirname "$rel")"
    cp -a "$repo/$rel" "$backup/$rel"
done
cp /etc/ratos-kalico-build "$backup/manifest"
sudo bash "$files/install-node22.sh"
sudo systemctl stop "$service"
moved=0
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
        sudo install -o root -g root -m 0644 "$backup/manifest" /etc/ratos-kalico-build
        sudo rm -f -- "$drop"
        sudo systemctl daemon-reload || true
        sudo systemctl start "$service" || true
        echo "Repair failed; restored previous app. Backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
python3 "$files/patch_firmware_review.py" "$repo"
mv "$app/build" "$backup/build"
moved=1
cd "$app"
set -a
source /etc/ratos-kalico-configurator.env
set +a
export PATH="$prefix/bin:/usr/local/bin:/usr/bin:/bin"
[[ "$(node --version)" == v22.24.0 && "$(pnpm --version)" == 9.14.2 ]]
# Existing locked dependencies are unchanged; rebuild using Node 22. If native
# add-ons are incompatible, the old build and service are restored.
NODE_OPTIONS=--max-old-space-size=4096 NEXT_TELEMETRY_DISABLED=1 pnpm build
test -s build/BUILD_ID
mkdir -p build/cache
for wasm in scichart2d.wasm scichart3d.wasm scichart2d-nosimd.wasm scichart3d-nosimd.wasm; do test -s "public/$wasm"; done
sudo bash "$files/install-firmware-review.sh"
sudo install -d -m 0755 "$(dirname "$drop")"
printf '%s\n' '[Service]' "Environment=PATH=$prefix/bin:/usr/local/bin:/usr/bin:/bin" 'ExecStart=' "ExecStart=$prefix/bin/node $app/node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3000" | sudo tee "$drop" >/dev/null
sudo systemctl daemon-reload
sudo systemctl start "$service"
url=http://127.0.0.1:3000/configure
for i in $(seq 1 60); do
    if curl -fsS --max-time 5 "$url/wizard" >/dev/null; then break; fi
    sleep 2
done
curl -fsS --max-time 20 "$url/wizard" >/dev/null
curl -fsS --max-time 30 --get --data-urlencode 'input={"boardPath":"/home/pi/ratos-configurator/configuration/boards/btt-manta-m8p-20/"}' "$url/api/trpc/mcu.firmwareReview" | python3 -c 'import json,sys; assert "data" in json.load(sys.stdin)["result"]'
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$url/api/trpc/mcu.boardVersion")" == 403 ]]
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$url/api/debug-zip")" == 403 ]]
[[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' --data '{}' "$url/api/trpc/mcu.flashViaPath")" == 403 ]]
[[ ! -e /home/pi/printer_data/config/printer.cfg && ! -L /home/pi/printer_data/config/printer.cfg ]]
# Preserve the original stage: 7C hotfix is not a full successful 7D build.
sudo sed -i 's/^NODE_VERSION=.*/NODE_VERSION=v22.24.0/' /etc/ratos-kalico-build
printf '%s\n' 'FIRMWARE_REVIEW=operator-initiated-identify-only' 'MCU_FLASHING=blocked' 'SCICHART_ASSETS=present-not-browser-tested' | sudo tee -a /etc/ratos-kalico-build >/dev/null
echo "Phase 7E incremental firmware report UI installed. Backup: $backup"
