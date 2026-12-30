#!/usr/bin/env bash
# Incremental UI and bench review tool. No printer config, MCU I/O or image build.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
files=$here/files
repo=/home/pi/ratos-configurator
app=$repo/src
prefix=/opt/ratos-kalico-node-v22.24.0
service=ratos-configurator
manifest=/etc/ratos-kalico-build
[[ "$(id -un)" == pi && "$(dpkg --print-architecture)" == arm64 ]]
grep -Eq '^STAGE=phase7(d-remaining-runtime|e-firmware)-review$' "$manifest"
for flag in 'CONFIGURATOR_STATUS=preview-only' 'FIRMWARE_REVIEW=operator-initiated-identify-only' 'MCU_FLASHING=blocked' 'NODE_VERSION=v22.24.0' 'RATOS_CORE_LIVE_LOAD=blocked' 'RATOS_BEACON_LIVE_LOAD=blocked' 'RATOS_HOMING_LIVE_LOAD=blocked' 'RATOS_HEAT_SOAK_LIVE_LOAD=blocked' 'RATOS_RESONANCE_LIVE_LOAD=blocked'; do
    grep -Fxq "$flag" "$manifest"
done
! grep -q '^MCU_PROTOCOL_REVIEW=' "$manifest"
[[ "$(git -C "$repo" rev-parse HEAD)" == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ "$(git -C /home/pi/klipper rev-parse HEAD)" == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
for cfg in /home/pi/printer_data/config/{printer,RatOS}.cfg /var/lib/ratos-kalico-preview/config/{printer,RatOS}.cfg; do
    [[ ! -e "$cfg" && ! -L "$cfg" ]]
done
[[ "$(systemctl show -p PrivateDevices --value "$service")" == yes ]]
cmp "$here/../phase7e/overlay/files/firmware_identify.py" /usr/local/lib/ratos-kalico/firmware_identify.py
for path in /usr/local/lib/ratos-kalico/{protocol_review,protocol_report}.py /usr/local/sbin/ratos-kalico-protocol-review /var/lib/ratos-kalico-phase7g-review; do
    [[ ! -e "$path" && ! -L "$path" ]]
done
[[ -s "$app/build/BUILD_ID" && ! -L "$app/build" && -d "$app/node_modules" ]]
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 3 * 1024 * 1024 * 1024 )) || { echo 'Need 3 GiB free on the CM5'; exit 1; }
backup=$(mktemp -d /home/pi/ratos-7g-backup.XXXXXXXX)
paths=(src/server/routers/mcu.ts src/components/setup-steps/mcu/flash.tsx)
for rel in "${paths[@]}"; do
    mkdir -p "$backup/$(dirname "$rel")"
    cp -a "$repo/$rel" "$backup/$rel"
done
cp "$manifest" "$backup/manifest"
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
            sudo rm -f /usr/local/lib/ratos-kalico/{protocol_review,protocol_report}.py /usr/local/sbin/ratos-kalico-protocol-review
            sudo rmdir /var/lib/ratos-kalico-phase7g-review || true
        fi
        sudo install -o root -g root -m 0644 "$backup/manifest" "$manifest"
        sudo systemctl start "$service" || true
        echo "Repair failed; restored previous app. Backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
sudo systemctl stop "$service"
python3 "$files/patch_protocol_ui.py" "$repo"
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
[[ "$(systemctl show -p PrivateDevices --value "$service")" == yes ]]
[[ ! -e /home/pi/printer_data/config/printer.cfg && ! -L /home/pi/printer_data/config/printer.cfg ]]
installed=1
sudo install -d -o root -g root -m 0755 /var/lib/ratos-kalico-phase7g-review
for name in protocol_review.py protocol_report.py; do sudo install -o root -g root -m 0644 "$files/$name" /usr/local/lib/ratos-kalico/"$name"; done
sudo install -o root -g root -m 0755 "$files/ratos-kalico-protocol-review" /usr/local/sbin/ratos-kalico-protocol-review
printf '%s\n' 'MCU_PROTOCOL_REVIEW=operator-initiated-native-read-only' 'PHASE7G_STATUS=installed-target-test-pending' | sudo tee -a "$manifest" >/dev/null
echo "Phase 7G incremental protocol review installed. Backup: $backup"
