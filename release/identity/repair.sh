#!/usr/bin/env bash
# Attended existing-Pi repair; no G-code, printer service or firmware commands.
set -Eeuo pipefail
[[ $(id -un) == pi ]]
case "${1:-vcore}" in
    vcore) host=ratos-kalico; title='V-Core 3.2H 400';;
    voron) host=ratos-voron; title='Voron 2.4 350';;
    *) echo 'Expected vcore or voron' >&2; exit 2;;
esac
cfg=$HOME/printer_data/config
repo=$HOME/ratos-configurator
theme=$cfg/.theme
welcome=$cfg/RatOS
pin=692057f8f43ab4c915dfd03e734d4022d500787c
source=9a820c035a4f112a5c78087ab343b5523be62831
backup=$(mktemp -d "$HOME/ratos-branding-backup.XXXXXXXX")
tmp=$(mktemp -d); trap 'rm -rf -- "$tmp"' EXIT
[[ -d "$cfg" && ! -L "$cfg" && ! -L "$theme" ]]
git -C "$repo" show "$source:configuration/Logo-white.png" > "$tmp/Logo-white.png"
for f in sidebar-logo.svg favicon-32x32.png; do
    curl -fsSL --max-time 40 "https://raw.githubusercontent.com/Rat-OS/RatOS-theme/$pin/$f" -o "$tmp/$f"
done
[[ $(git hash-object "$tmp/Logo-white.png") == 69c10e3ae9845453f34ea712d022023833ee33e6 ]]
[[ $(git hash-object "$tmp/sidebar-logo.svg") == c807a4441e7c7ab2168e7ef7fd956e55420ff61a ]]
[[ $(git hash-object "$tmp/favicon-32x32.png") == 2720163e8615ed4576e7b2ae64c22f76a8cc68f5 ]]
curl -fsS 'http://127.0.0.1/server/database/item?namespace=mainsail' > "$backup/mainsail.json"
if [[ -d "$theme" ]]; then cp -a "$theme" "$backup/"; fi
mkdir -p "$theme"
for f in sidebar-logo.svg favicon-32x32.png; do
    [[ ! -L "$theme/$f" ]]
    install -m 0644 "$tmp/$f" "$theme/$f"
done
if [[ -L "$welcome" ]]; then
    # Never overwrite a linked configuration tree; accept only the exact asset.
    cmp "$welcome/Logo-white.png" "$tmp/Logo-white.png"
else
    mkdir -p "$welcome"
    [[ ! -L "$welcome/Logo-white.png" ]]
    if [[ -f "$welcome/Logo-white.png" ]]; then cp -a "$welcome/Logo-white.png" "$backup/"; fi
    install -m 0644 "$tmp/Logo-white.png" "$welcome/Logo-white.png"
fi
# Check the actual served content, including its type/hash; avoid false success.
curl -fsS 'http://127.0.0.1/server/files/config/RatOS/Logo-white.png' -o "$tmp/served.png"
cmp "$tmp/served.png" "$tmp/Logo-white.png"
python3 - "$title" <<'PY2' | curl -fsS -H 'Content-Type: application/json' --data-binary @- http://127.0.0.1/server/database/item
import json,sys
print(json.dumps({'namespace':'mainsail','key':'general.printername','value':sys.argv[1]}))
PY2
echo
sudo cp -a /etc/hostname /etc/hosts "$backup/"
sudo hostnamectl set-hostname "$host"
sudo python3 - "$host" <<'PY2'
from pathlib import Path
import re,sys
p=Path('/etc/hosts'); lines=p.read_text().splitlines(); keep=[l for l in lines if not re.match(r'^\s*127\.0\.1\.1(?:\s|$)',l)]
p.write_text('\n'.join(keep+[f'127.0.1.1\t{sys.argv[1]}'])+'\n')
PY2
if [[ ! -e /etc/ratos-release && ! -L /etc/ratos-release ]]; then
    printf '%s\n' 'MainsailOS 3.0.2 / RatOS-Kalico' | sudo tee /etc/ratos-release >/dev/null
fi
# Keep the existing system install; do not upgrade/remove OS packages.
if ! command -v avahi-daemon >/dev/null; then
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends avahi-daemon libnss-mdns
fi
if [[ -f /etc/avahi/avahi-daemon.conf ]]; then
    sudo cp -a /etc/avahi/avahi-daemon.conf "$backup/"
    sudo sed -i -E '/^[[:space:]]*host-name[[:space:]]*=/d' /etc/avahi/avahi-daemon.conf
fi
sudo systemctl enable avahi-daemon
sudo systemctl restart avahi-daemon
echo "Mainsail: http://$host.local/"
echo "Backup: $backup"
echo "Welcome image served correctly. No Kalico restart or firmware update."
