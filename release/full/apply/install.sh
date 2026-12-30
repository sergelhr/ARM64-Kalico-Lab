#!/usr/bin/env bash
# Install the qualified Save & Apply menu; NEVER start Klipper in this installer.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=/home/pi/ratos-configurator
app=$repo/src
service=ratos-configurator
root=/usr/local/share/ratos-kalico-apply
live=/home/pi/ratos-kalico-live
manifest=/etc/ratos-kalico-build
unit_dir=/etc/systemd/system
drop=$unit_dir/klipper.service.d/95-ratos-kalico-qualified.conf
host=$unit_dir/ratos-kalico-host-mcu.service
socket=$unit_dir/ratos-kalico-apply.socket
broker=$unit_dir/ratos-kalico-apply@.service
[[ $(id -un) == pi && $# == 1 && $(dpkg --print-architecture) == arm64 ]] || { echo "Run as pi: bash install.sh /home/pi/ratos-full-SESSION"; exit 2; }
[[ $(systemctl show -p ActiveState --value klipper.service) == inactive ]]
[[ $(systemctl is-enabled klipper.service 2>/dev/null || true) == disabled ]]
[[ $(systemctl show -p User --value klipper.service) == pi ]]
grep -Fxq 'STAGE=consolidated-arm64-commissioning' "$manifest"
if grep -Fxq 'CONFIGURATION_SAVE=integrated-qualified-save-and-apply' "$manifest"; then
    echo 'Save & Apply is already integrated. Use the Configurator wizard; no rebuild needed.'; exit 0
fi
grep -Fxq 'CONFIGURATION_SAVE=persistent-candidate-only' "$manifest"
[[ $(git -C "$repo" rev-parse HEAD) == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ $(git -C /home/pi/klipper rev-parse HEAD) == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
[[ $(systemctl show -p ProtectSystem --value "$service") == strict ]]
[[ $(systemctl show -p PrivateDevices --value "$service") == yes ]]
[[ $(systemctl show -p NoNewPrivileges --value "$service") == yes ]]
# Existing provisioned LAN proxy (no tunnel); do not widen access.
[[ -f /etc/nginx/conf.d/ratos-kalico-lan.conf ]]
grep -Fq '# RatOS-Kalico LAN direct HTTP v1' /etc/nginx/conf.d/ratos-kalico-lan.conf
systemctl is-active --quiet nginx
systemctl is-active --quiet "$service"
systemctl is-active --quiet ratos-kalico-o2s.socket
[[ -d /home/pi/printer_data/comms && -d /home/pi/printer_data/gcodes && -d /home/pi/printer_data/logs ]]
[[ -d "$app/build" && ! -L "$app/build" && -s "$app/build/BUILD_ID" ]]
for path in "$root" "$live" "$drop" "$host" "$socket" "$broker"; do [[ ! -e "$path" && ! -L "$path" ]]; done
(( $(df -B1 --output=avail "$app" | tail -1) >= 3*1024*1024*1024 )) || { echo 'Need 3 GiB free'; exit 1; }
backup=$(mktemp -d /home/pi/ratos-apply-ui-backup.XXXXXXXX)
paths=(src/server/routers/printer.ts src/components/setup-steps/wizard-complete.tsx src/components/setup-steps/index.tsx src/app/wizard/page.tsx)
for rel in "${paths[@]}"; do
    mkdir -p "$backup/$(dirname "$rel")"
    cp -a "$repo/$rel" "$backup/$rel"
done
cp "$manifest" "$backup/manifest"
python3 "$here/worker.py" prepare "$1"
moved=0
installed=0
rollback() {
    rc=$?
    trap - EXIT
    if (( rc != 0 )); then
        sudo systemctl stop "$service" || true
        for rel in "${paths[@]}"; do cp -a "$backup/$rel" "$repo/$rel"; done
        rm -f "$repo/src/server/helpers/ratos-kalico-apply.ts"
        if (( moved )); then
            [[ ! -d "$app/build" ]] || mv "$app/build" "$backup/failed-build"
            mv "$backup/build" "$app/build"
        fi
        if (( installed )); then
            sudo systemctl disable --now ratos-kalico-apply.socket || true
            sudo rm -f "$drop" "$host" "$socket" "$broker"
            sudo rm -f "$root/worker.py" "$root/broker.py" "$root/approval.json"
            sudo rmdir "$root" || true
            sudo systemctl daemon-reload || true
        fi
        sudo install -m 0644 "$backup/manifest" "$manifest"
        sudo systemctl start "$service" || true
        # The qualified source session remains untouched. Keep failed
        # preparation for inspection; free the fixed name for a retry.
        mv "$live" "$backup/prepared-live" || true
        echo "Previous Configurator restored; backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
/home/pi/klippy-env/bin/python "$here/worker.py" check-native
sudo systemctl stop "$service"
python3 "$here/patch.py" "$repo"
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
sudo install -d -o root -g root -m 0755 "$root" "$(dirname "$drop")"
sudo install -o root -g root -m 0644 "$here/worker.py" "$here/broker.py" "$live/approval.json" "$root/"
# Stable unprivileged Linux MCU, using the exact ELF from the passed session.
sudo tee "$host" >/dev/null <<'UNIT'
[Unit]
Description=RatOS-Kalico qualified Linux MCU
PartOf=klipper.service
[Service]
Type=simple
User=pi
Group=pi
RuntimeDirectory=ratos-kalico-host
RuntimeDirectoryMode=0750
ExecStart=/home/pi/ratos-kalico-live/runtime/out/klipper.elf -I /run/ratos-kalico-host/mcu -m 0660
ExecStartPost=/usr/bin/python3 -I /usr/local/share/ratos-kalico-apply/worker.py wait-host
Restart=no
NoNewPrivileges=yes
UNIT
# Match MainsailOS's standard Klippy API and log paths. No autostart.
sudo tee "$drop" >/dev/null <<'UNIT'
[Unit]
Requires=ratos-kalico-host-mcu.service
After=ratos-kalico-host-mcu.service
[Service]
User=pi
Group=pi
ExecStartPre=/usr/bin/test -f /home/pi/ratos-kalico-live/installed.json
ExecStart=
ExecStart=/home/pi/klippy-env/bin/python /home/pi/ratos-kalico-live/runtime/klippy/klippy.py /home/pi/printer_data/config/printer.cfg -I /home/pi/printer_data/comms/klippy.serial -l /home/pi/printer_data/logs/klippy.log -a /home/pi/printer_data/comms/klippy.sock
Restart=no
UNIT
sudo tee "$socket" >/dev/null <<'UNIT'
[Unit]
Description=RatOS-Kalico qualified Apply socket
[Socket]
ListenStream=/run/ratos-kalico-apply/control.sock
SocketUser=root
SocketGroup=pi
SocketMode=0660
DirectoryMode=0755
Accept=yes
MaxConnections=1
RemoveOnStop=yes
[Install]
WantedBy=sockets.target
UNIT
sudo tee "$broker" >/dev/null <<'UNIT'
[Unit]
Description=RatOS-Kalico qualified Apply operation (%i)
[Service]
Type=exec
ExecStart=/usr/bin/python3 -I /usr/local/share/ratos-kalico-apply/broker.py
StandardInput=socket
StandardOutput=socket
StandardError=journal
User=root
Group=root
UMask=0077
RuntimeMaxSec=200
TimeoutStopSec=15
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=/home/pi/ratos-kalico-live /home/pi/printer_data/config /run/ratos-kalico-flash
PrivateTmp=yes
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX
UNIT
sudo systemctl daemon-reload
sudo systemd-analyze verify "$host" "$socket" "$broker" "$unit_dir/klipper.service"
sudo systemctl enable --now ratos-kalico-apply.socket
# Deliberately invalid request must be denied before any hardware operation.
python3 - <<'PY'
import json,socket
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
    s.settimeout(10);s.connect('/run/ratos-kalico-apply/control.sock')
    s.sendall(b'{"snapshot":"invalid","isolated":false}\n')
    assert json.loads(s.makefile('rb').readline())['ok'] is False
PY
sudo systemctl start "$service"
url=http://127.0.0.1:3000/configure
for i in $(seq 1 60); do
    if curl -fsS --max-time 5 "$url/wizard" >/dev/null 2>&1; then break; fi
    sleep 2
done
curl -fsS --max-time 20 "$url/wizard" >/dev/null
# Test that an unconfirmed apply is denied at the public procedure schema.
code=$(curl -sS -o "$backup/refused.json" -w '%{http_code}' -H 'Content-Type: application/json' --data '{"apply":true,"isolated":false}' "$url/api/trpc/printer.exportReviewBundle")
[[ "$code" == 400 ]]
[[ $(systemctl show -p ActiveState --value klipper.service) == inactive ]]
[[ $(systemctl show -p ActiveState --value ratos-kalico-host-mcu.service) == inactive ]]
sudo sed -i 's/^CONFIGURATION_SAVE=.*/CONFIGURATION_SAVE=qualified-save-and-apply/' "$manifest"
trap - EXIT
echo "Save & Apply available. Backup: $backup"
echo "Open http://ratos-kalico.local/configure/wizard. Same qualified selection only; confirm physical isolation."
echo "Klipper remains stopped; no MCU operation by installer."
