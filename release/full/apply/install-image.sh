#!/usr/bin/env bash
# Image chroot only: install the first-activation socket and fixed service
# units. Do not start services or qualify/activate a printer during build.
set -Eeuo pipefail
[[ $(id -u) == 0 && $# == 0 ]]
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=/usr/local/share/ratos-kalico-apply
unit_dir=/etc/systemd/system
drop=$unit_dir/klipper.service.d/95-ratos-kalico-qualified.conf
host=$unit_dir/ratos-kalico-host-mcu.service
socket=$unit_dir/ratos-kalico-apply.socket
broker=$unit_dir/ratos-kalico-apply@.service
manifest=/etc/ratos-kalico-build
grep -Fxq 'STAGE=consolidated-arm64-commissioning' "$manifest"
for path in "$root" /home/pi/ratos-kalico-live /var/lib/ratos-kalico-apply "$drop" "$host" "$socket" "$broker"; do
    [[ ! -e "$path" && ! -L "$path" ]]
done
for name in printer RatOS; do
    [[ ! -e /home/pi/printer_data/config/$name.cfg && ! -L /home/pi/printer_data/config/$name.cfg ]]
done
install -d -o root -g root -m 0755 "$root" "$(dirname "$drop")"
install -o root -g root -m 0644 "$here/"{worker.py,broker.py,first_apply.py} "$root/"
printf '%s\n' 'first-attended-cold-activation-v1' > "$root/integrated-first-activation"
chmod 0644 "$root/integrated-first-activation"
cat > "$host" <<'UNIT'
[Unit]
Description=RatOS-Kalico qualified Linux MCU
PartOf=klipper.service
ConditionPathExists=/home/pi/ratos-kalico-live/installed.json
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
cat > "$drop" <<'UNIT'
[Unit]
Requires=ratos-kalico-host-mcu.service
After=ratos-kalico-host-mcu.service
[Service]
User=pi
Group=pi
ExecStart=
ExecStart=/usr/local/share/ratos-kalico-apply/start-klippy.sh
Restart=no
UNIT
cat > "$root/start-klippy.sh" <<'START'
#!/usr/bin/env bash
set -Eeuo pipefail
live=/home/pi/ratos-kalico-live
config=/home/pi/printer_data/config/printer.cfg
if [[ -f "$live/installed.json" && ! -L "$live/installed.json" ]]; then
    script="$live/runtime/klippy/klippy.py"
else
    # The explicitly installed, hash-pinned Z-only legacy profile can
    # still be used. Do not fall back to an arbitrary unqualified config.
    cmp -s "$config" /usr/local/share/ratos-kalico-commissioning/z-commissioning.cfg || {
        echo 'No qualified full configuration; use Save & Apply.' >&2; exit 1;
    }
    script=/home/pi/klipper/klippy/klippy.py
fi
exec /home/pi/klippy-env/bin/python "$script" "$config" -I /home/pi/printer_data/comms/klippy.serial -l /home/pi/printer_data/logs/klippy.log -a /home/pi/printer_data/comms/klippy.sock
START
chmod 0755 "$root/start-klippy.sh"
cat > "$socket" <<'UNIT'
[Unit]
Description=RatOS-Kalico first qualified Apply socket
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
cat > "$broker" <<'UNIT'
[Unit]
Description=RatOS-Kalico first qualified Apply operation (%i)
[Service]
Type=exec
ExecStart=/usr/bin/python3 -I /usr/local/share/ratos-kalico-apply/first_apply.py
StandardInput=socket
StandardOutput=socket
StandardError=journal
User=root
Group=root
UMask=0077
RuntimeMaxSec=620
TimeoutStopSec=15
ProtectSystem=strict
ProtectHome=read-only
StateDirectory=ratos-kalico-apply
StateDirectoryMode=0755
ReadWritePaths=/run/ratos-kalico-flash
PrivateTmp=yes
NoNewPrivileges=yes
RestrictAddressFamilies=AF_UNIX
UNIT
# Enabling a listening socket is not starting Klipper. Every physical step
# remains gated by the broker and an explicit operator request.
systemctl --root=/ disable klipper.service
systemctl --root=/ enable ratos-kalico-apply.socket
test ! -e "$root/approval.json"
test ! -e /var/lib/ratos-kalico-apply/approval.json
echo 'Integrated first Save & Apply service installed; no qualification or activation performed.'
