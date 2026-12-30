#!/usr/bin/env bash
# Run as pi on the Phase 7C CM5, not on the VM. No firmware or printer changes.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=/home/pi/ratos-configurator
app=$repo/src
conf=/home/pi/printer_data/config
state=/var/lib/ratos-kalico-preview
service=ratos-configurator
[[ $(id -un) == pi ]]
grep -Fx 'STAGE=phase7c-beacon-homing-review' /etc/ratos-kalico-build
grep -Fx 'CONFIGURATOR_STATUS=preview-only' /etc/ratos-kalico-build
[[ "$(git -C "$repo" rev-parse HEAD)" == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ ! -e "$conf/printer.cfg" && ! -L "$conf/printer.cfg" ]]
[[ ! -e "$state/config/printer.cfg" && ! -L "$state/config/printer.cfg" ]]
[[ ! -e "$state/data/last-printer-settings.json" && ! -L "$state/data/last-printer-settings.json" ]]
grep -Fq 'RatOS-Kalico preview: printer and system changes are disabled.' "$app/server/trpc.ts"
[[ -s "$app/build/BUILD_ID" && ! -L "$app/build" ]]
test -d "$app/node_modules"
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 3 * 1024 * 1024 * 1024 )) || { echo "Need 3 GiB of free disk space on the Pi" >&2; exit 1; }
backup=$(mktemp -d /home/pi/ratos-ui2-backup.XXXXXX)
files=(src/components/setup-steps/mcu/flash.tsx src/components/setup-steps/mcu-preparation.tsx src/components/setup-steps/index.tsx src/components/setup-steps/wizard-complete.tsx)
for f in "${files[@]}"; do
    mkdir -p "$backup/$(dirname "$f")"
    cp -a "$repo/$f" "$backup/$f"
done
cp -a "$app/server/trpc.ts" "$backup/trpc.ts"
sudo -v
sudo systemctl stop "$service"
moved=0
rollback() {
    rc=$?
    trap - EXIT
    if (( rc != 0 )); then
        echo "Repair failed; restoring previous Configurator sources and build at $backup" >&2
        sudo systemctl stop "$service" || true
        for f in "${files[@]}"; do cp -a "$backup/$f" "$repo/$f"; done
        if (( moved )); then
            if [[ -d "$app/build" ]]; then mv "$app/build" "$backup/failed-build"; fi
            mv "$backup/build" "$app/build"
        fi
        sudo systemctl start "$service" || true
    fi
    exit "$rc"
}
trap rollback EXIT
python3 "$here/patch_firmware_preview.py" "$repo"
mv "$app/build" "$backup/build"
moved=1
cd "$app"
set -a
source /etc/ratos-kalico-configurator.env
set +a
NODE_OPTIONS=--max-old-space-size=4096 NEXT_TELEMETRY_DISABLED=1 pnpm build
test -s build/BUILD_ID
mkdir -p build/cache
cmp "$backup/trpc.ts" "$app/server/trpc.ts"
sudo systemctl start "$service"
url=http://127.0.0.1:3000/configure
for i in $(seq 1 60); do
    if curl -fsS --max-time 5 "$url/wizard" >/dev/null; then break; fi
    sleep 2
done
curl -fsS --max-time 20 "$url/wizard" >/dev/null
curl -fsS --max-time 45 "$url/api/trpc/printer.printers" | python3 -c '
import json,sys
data=json.load(sys.stdin)["result"]["data"]
names={(p["manufacturer"],p["name"]) for p in data}
assert {("Voron Design","V2.4"),("Rat Rig","V-Core 3.2H")} <= names, names'
[[ "$(curl -sS -o /dev/null -w '%{http_code}' "$url/api/trpc/debugFileList")" == 403 ]]
[[ "$(curl -sS -o /dev/null -w '%{http_code}' "$url/api/debug-zip")" == 403 ]]
[[ ! -e "$conf/printer.cfg" && ! -L "$conf/printer.cfg" ]]
systemctl is-active "$service"
echo "Configurator firmware-preview repair complete. Backup retained at $backup"
echo "Reload /configure/wizard in the SSH-tunneled browser. Choose the board and Continue without firmware validation. No machine control."
