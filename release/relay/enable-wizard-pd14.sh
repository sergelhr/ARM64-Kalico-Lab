#!/usr/bin/env bash
# Opt-in Manta PD14 restoration for the existing direct USB wizard. Does not
# itself compile, flash, restart Klipper, control power or activate configs.
set -Eeuo pipefail
[[ $(id -un) == pi && $# == 0 && $(dpkg --print-architecture) == arm64 ]]
repo=/home/pi/ratos-configurator
app=$repo/src
panel=$app/components/setup-steps/mcu/flash.tsx
helpers=/usr/local/share/ratos-kalico-controls
manifest=/etc/ratos-kalico-build
cache=/var/lib/ratos-kalico-preview/data/firmware/btt-manta-m8p-20
socket=ratos-kalico-o2s.socket
service=ratos-configurator
files=(compile-firmware.sh firmware-check.py o2s-broker.py)
grep -Fxq 'STAGE=consolidated-arm64-commissioning' "$manifest"
grep -Eq '^MCU_FLASHING=(wizard-direct-usb-manta-o2s|wizard-catalogue-stm32-direct)$' "$manifest"
grep -Fxq 'CONFIGURATION_SAVE=persistent-candidate-only' "$manifest"
[[ $(git -C "$repo" rev-parse HEAD) == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
[[ $(git -C /home/pi/klipper rev-parse HEAD) == d13618c659f49b1a9235c80a5b16fc4cc6967952 ]]
if grep -Fxq 'MANTA_STARTUP_PINS=PD14' "$manifest"; then echo 'PD14 wizard patch already installed'; exit 0; fi
[[ $(systemctl show -p ActiveState --value klipper.service) == inactive ]] || { echo 'Stop Klipper explicitly before updating firmware controls.' >&2; exit 1; }
for p in PrivateDevices NoNewPrivileges; do [[ $(systemctl show -p "$p" --value "$service") == yes ]]; done
[[ $(systemctl show -p ProtectSystem --value "$service") == strict ]]
systemctl is-active --quiet "$socket"
[[ -f "$panel" && ! -L "$panel" && -s "$app/build/BUILD_ID" && ! -L "$app/build" ]]
[[ ! -L "$cache" ]]; [[ ! -e "$cache" || -d "$cache" ]]
for f in "${files[@]}"; do [[ -f "$helpers/$f" && ! -L "$helpers/$f" && $(stat -c %u "$helpers/$f") == 0 ]]; done
busy() { systemctl list-units 'ratos-kalico-o2s@*.service' 'ratos-kalico-identify@*.service' --state=activating,active --no-legend | grep -q 'ratos-kalico-.*@'; }
if busy; then echo 'Wait for ongoing firmware operations'; exit 1; fi
read -r -p 'Confirm heaters/motors and relay CONTROL signal are electrically isolated, and supply will remain stable through MCU reset (type ISOLATED): ' confirmed
[[ "$confirmed" == ISOLATED ]] || { echo 'Cancelled'; exit 1; }
available=$(df -B1 --output=avail "$app" | tail -n 1)
(( available >= 2*1024*1024*1024 )) || { echo 'Need 2 GiB free for UI backup and rebuild'; exit 1; }
backup=$(mktemp -d /home/pi/ratos-pd14-backup.XXXXXXXX)
mkdir "$backup/original" "$backup/patched"
cp -a "$panel" "$backup/original/flash.tsx"
cp "$manifest" "$backup/original/manifest"
for f in "${files[@]}"; do cp "$helpers/$f" "$backup/original/$f"; done
# Strict anchor replacements support both the two-board and catalogue UI.
python3 - "$backup" <<'PY'
import pathlib,sys
b=pathlib.Path(sys.argv[1]); orig=b/'original'; patched=b/'patched'
def once(s,a,c):
    if s.count(a)!=1: raise ValueError('Unexpected source anchor: '+a[:100])
    return s.replace(a,c,1)
s=(orig/'compile-firmware.sh').read_text()
s=once(s, '''        # The user's no-relay build must not set PD14 during firmware startup.
        sed -i 's/^CONFIG_INITIAL_PINS="PD14"$/CONFIG_INITIAL_PINS=""/' .config''', '''        # Restore the pinned upstream Manta PS-ON startup value, only for this board.
        grep -Fxq 'CONFIG_INITIAL_PINS="PD14"' .config''')
(patched/'compile-firmware.sh').write_text(s)
s=(orig/'firmware-check.py').read_text()
s=once(s,'vals.get("CONFIG_INITIAL_PINS","")==""','vals.get("CONFIG_INITIAL_PINS","")==("PD14" if board=="btt-manta-m8p-20" else "")')
s=once(s,'    require(d.get("commands") and d.get("responses"), "Missing dictionary")','''    require(d["config"].get("INITIAL_PINS", "")==("PD14" if board=="btt-manta-m8p-20" else ""), "Wrong dictionary startup pins")
    require(d.get("commands") and d.get("responses"), "Missing dictionary")''')
s=once(s,'initial_pins="",hardware_tested=False','initial_pins="PD14" if board=="btt-manta-m8p-20" else "",hardware_tested=False')
(patched/'firmware-check.py').write_text(s)
s=(orig/'o2s-broker.py').read_text()
s=once(s,'    require(d["config"].get("INITIAL_PINS", "") == "", "Candidate declares startup pins; relay-free firmware required")','''    # Opt-in pinned upstream Manta startup setting; no other startup pins allowed.
    expected_pins = "PD14" if board == "btt-manta-m8p-20" else ""
    require(d["config"].get("INITIAL_PINS", "") == expected_pins, "Unexpected startup pins for selected board")
    # Revalidate resolved config and binary/metadata before USB access.
    if board == "btt-manta-m8p-20":
        config = policy.read_file(board, "firmware.config", pi_uid, 128, 64*1024)
        import importlib.util
        spec = importlib.util.spec_from_file_location("ratos_firmware_check", Path(__file__).parent / "firmware-check.py")
        check = importlib.util.module_from_spec(spec); spec.loader.exec_module(check)
        with tempfile.TemporaryDirectory(prefix="ratos-pd14-config-") as temp:
            cfg = Path(temp) / "firmware.config"; cfg.write_bytes(config)
            check.config(board, cfg)''')
(patched/'o2s-broker.py').write_text(s)
s=(orig/'flash.tsx').read_text()
old='Compile for the selected board with USB and no relay startup pin. Compilation does not touch hardware.'
cat='Compiles the pinned Kalico source using the selected RatOS board profile. No hardware connection is needed.'
if old in s:
    s=once(s, '<p>'+old+'</p>', '''<p>{firmwareBoard === 'btt-manta-m8p-20' ? 'Manta startup profile: PD14 restored from pinned RatOS. Compile a new candidate before flashing.' : 'Compile the selected board with no relay startup pin.'} Compilation does not touch hardware.</p>''')
elif cat in s:
    s=once(s, '<p>'+cat+'</p>', '''<p>{firmwareBoard === 'btt-manta-m8p-20' ? 'Manta startup profile: PD14 restored from pinned RatOS. Compile a new candidate before flashing.' : 'Compiles the pinned Kalico source using the selected RatOS board profile.'} No hardware connection is needed.</p>''')
else: raise ValueError('Unknown wizard firmware panel')
confirm='Klipper is stopped, the selected board is connected normally, and heaters, motors and relay signal are electrically isolated.'
# Existing releases use slightly different labels; only extend if exact anchor is present.
if confirm in s:
    s=once(s,confirm,confirm+' Power remains stable even during MCU reset and DFU.')
(patched/'flash.tsx').write_text(s)
PY
bash -n "$backup/patched/compile-firmware.sh"
python3 -m py_compile "$backup/patched/firmware-check.py" "$backup/patched/o2s-broker.py"
# Build offline UI before changing the compiler/security broker. Exact previous
# candidate preserved; no change to other boards or their firmware cache.
sudo -v
moved=0; modified=0; cache_moved=0; socket_stopped=0
rollback() {
    rc=$?; trap - EXIT
    if (( rc != 0 )); then
        sudo systemctl stop "$service" || true
        cp -a "$backup/original/flash.tsx" "$panel"
        if (( moved )); then
            [[ ! -d "$app/build" ]] || mv "$app/build" "$backup/failed-build"
            mv "$backup/build" "$app/build"
        fi
        if (( modified )); then
            for f in "${files[@]}"; do mode=0644; [[ "$f" != compile-firmware.sh ]] || mode=0755; sudo install -o root -g root -m "$mode" "$backup/original/$f" "$helpers/$f"; done
            sudo install -m 0644 "$backup/original/manifest" "$manifest"
        fi
        if (( cache_moved )); then [[ ! -e "$cache" ]] || mv "$cache" "$backup/failed-candidate"; mv "$backup/previous-manta-candidate" "$cache"; fi
        if (( socket_stopped )); then sudo systemctl start "$socket" || true; fi
        sudo systemctl start "$service" || true
        echo "Previous controls restored; backup: $backup" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
sudo systemctl stop "$service"
cp "$backup/patched/flash.tsx" "$panel"
mv "$app/build" "$backup/build"; moved=1
cd "$app"
set -a; source /etc/ratos-kalico-configurator.env; set +a
export PATH=/opt/ratos-kalico-node-v22.24.0/bin:/usr/local/bin:/usr/bin:/bin
[[ $(node --version) == v22.24.0 && $(pnpm --version) == 9.14.2 ]]
NODE_OPTIONS=--max-old-space-size=4096 NEXT_TELEMETRY_DISABLED=1 pnpm build
test -s build/BUILD_ID; mkdir -p build/cache
sudo systemctl stop "$socket"; socket_stopped=1
if busy; then echo 'Firmware operation active; refusing helper changes'; exit 1; fi
[[ $(systemctl show -p ActiveState --value klipper.service) == inactive ]]
# Invalidate only the old Manta candidate; compiler will rebuild on next click.
if [[ -d "$cache" ]]; then mv "$cache" "$backup/previous-manta-candidate"; cache_moved=1; fi
modified=1
for f in "${files[@]}"; do mode=0644; [[ "$f" != compile-firmware.sh ]] || mode=0755; sudo install -o root -g root -m "$mode" "$backup/patched/$f" "$helpers/$f"; done
sudo systemctl start "$socket"
sudo systemctl start "$service"
for i in $(seq 1 60); do curl -fsS --max-time 5 http://127.0.0.1:3000/configure/wizard >/dev/null 2>&1 && break; sleep 2; done
curl -fsS --max-time 20 http://127.0.0.1:3000/configure/wizard >/dev/null
printf 'MANTA_STARTUP_PINS=PD14\n' | sudo tee -a "$manifest" >/dev/null
trap - EXIT
echo "PD14 wizard ready. Previous firmware is in $backup. Refresh UI, detect, then compile a new candidate. No hardware operation executed."
