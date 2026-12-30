#!/usr/bin/env bash
# Fix only the Configurator sidebar link to an explicit local Mainsail origin.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# == 1 ]] || { echo "Usage: $0 LOCAL_MAINSAIL_URL"; exit 2; }
mainsail_url=$(python3 "$here/patch_navigation.py" "$1")
repo=/home/pi/ratos-configurator
app=$repo/src
prefix=/opt/ratos-kalico-node-v22.24.0
service=ratos-configurator
manifest=/etc/ratos-kalico-build
[[ "$(id -un)" == pi && "$(dpkg --print-architecture)" == arm64 ]]
for flag in 'CONFIGURATOR_STATUS=preview-only' 'MCU_FLASHING=blocked' 'NODE_VERSION=v22.24.0' 'RATOS_CORE_LIVE_LOAD=blocked' 'RATOS_BEACON_LIVE_LOAD=blocked' 'RATOS_HOMING_LIVE_LOAD=blocked' 'RATOS_HEAT_SOAK_LIVE_LOAD=blocked' 'RATOS_RESONANCE_LIVE_LOAD=blocked' 'MCU_PROTOCOL_REVIEW=operator-initiated-native-read-only'; do
    grep -Fxq "$flag" "$manifest"
done
grep -Fxq 'PHASE7H_STATUS=export-installed-review-only' "$manifest"
grep -Fxq 'PHASE7H_SIZE_FORMAT=number-string-xyz' "$manifest"
grep -Fxq 'PHASE7H_BOARD_BADGES=historical-bench-report' "$manifest"
grep -Fxq 'PHASE7H_DOWNLOAD=direct-http-timeout' "$manifest"
! grep -q '^PHASE7I_NAVIGATION=' "$manifest"
[[ "$(git -C "$repo" rev-parse HEAD)" == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ "$(git -C /home/pi/klipper rev-parse HEAD)" == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
audit=/var/lib/ratos-kalico-phase7g-review/protocol-audit.json
[[ -f "$audit" && ! -L "$audit" && "$(stat -c '%u:%a' "$audit")" == 0:644 ]]
python3 - "$audit" <<'PY'
import json,sys
d=json.load(open(sys.argv[1]))
assert d["stage"]=="phase7g-native-protocol-review" and d["host_commit"]=="d13618c659f49b1a9235c80a5b16fc4cc6967952"
assert d["both_read_only_protocols_passed"] is True and d["beacon_usb_identified"] is True
assert d["operational"] is False and d["printer_config_activated"] is False
PY
guard() {
    for cfg in /home/pi/printer_data/config/{printer,RatOS}.cfg /var/lib/ratos-kalico-preview/config/{printer,RatOS}.cfg; do
        [[ ! -e "$cfg" && ! -L "$cfg" ]] || { echo "Configuration exists: $cfg" >&2; return 1; }
    done
    [[ "$(systemctl show -p PrivateDevices --value "$service")" == yes ]]
}
guard
[[ -s "$app/build/BUILD_ID" && ! -L "$app/build" && -d "$app/node_modules" ]]
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 3 * 1024 * 1024 * 1024 )) || { echo 'Need 3 GiB free on the CM5'; exit 1; }
backup=$(mktemp -d /home/pi/ratos-7i-navigation-backup.XXXXXXXX)
paths=(src/app/sidebar-nav.tsx)
for rel in "${paths[@]}"; do
    mkdir -p "$backup/$(dirname "$rel")"
    cp -a "$repo/$rel" "$backup/$rel"
done
cp "$manifest" "$backup/manifest"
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
        sudo install -o root -g root -m 0644 "$backup/manifest" "$manifest"
        sudo systemctl start "$service" || true
        echo "Repair failed; restored previous app. Backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
sudo systemctl stop "$service"
python3 "$here/patch_navigation.py" "$repo" "$mainsail_url"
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
# Test the new exact export with the synthetic Phase 5 fixture, not user selections.
PYTHONDONTWRITEBYTECODE=1 python3 "$here/../phase7h/smoke_api.py" "$here/../phase7h/tests/synthetic-smoke-profile.json"
grep -rqF -- "$mainsail_url" "$app/build/static"
curl -fsS --max-time 30 --get --data-urlencode 'input={"boardPath":"/home/pi/ratos-configurator/configuration/boards/btt-manta-m8p-20/"}' "$url/api/trpc/mcu.firmwareReview" | python3 -c 'import json,sys; assert "data" in json.load(sys.stdin)["result"]'
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$url/api/trpc/mcu.boardVersion")" == 403 ]]
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$url/api/debug-zip")" == 403 ]]
[[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' --data '{}' "$url/api/trpc/mcu.flashViaPath")" == 403 ]]
guard
printf '%s\n' 'PHASE7I_NAVIGATION=explicit-local-origin' | sudo tee -a "$manifest" >/dev/null
echo "Phase 7I Mainsail navigation repair installed. Backup: $backup"
