#!/usr/bin/env bash
# Unprivileged, offline, fixed board and pinned source; never flash.
set -Eeuo pipefail
export PATH=/usr/bin:/bin LC_ALL=C
[[ $(id -un) == pi && $# == 1 ]]
board=$1
case "$board" in
 btt-manta-m8p-20) base=$board; sha=4adf0591de2377981bee3c92c23ae2bac6c9a12fef5e23595dd8e19c0cd1ea7e;;
 ldo-orbitool-o2s-t0) base=ldo-orbitool-o2s; sha=4bbc7bb6d7c443fedebee8d40749a8afc68bab1da48759d7672ae5a9917fe673;;
 *) exit 2;;
esac
[[ "$sha" =~ ^[0-9a-f]{64}$ ]] || { echo "Invalid pinned SHA-256 for $board" >&2; exit 1; }
pin=d13618c659f49b1a9235c80a5b16fc4cc6967952
repo=/home/pi/klipper
cfgrepo=/home/pi/ratos-configurator
root=/var/lib/ratos-kalico-preview/data/firmware
helper=/usr/local/share/ratos-kalico-controls/firmware-check.py
[[ $(git -C "$repo" rev-parse HEAD) == "$pin" ]]
[[ $(git -C "$cfgrepo" rev-parse HEAD) == 9a820c035a4f112a5c78087ab343b5523be62831 ]]
for cmd in git make arm-none-eabi-gcc arm-none-eabi-objcopy python3 flock tar; do command -v "$cmd" >/dev/null || { echo "Missing compiler tool $cmd" >&2; exit 1; }; done
umask 077
mkdir -p "$root"
[[ -d "$root" && ! -L "$root" ]]
exec 9>"$root/.compile.lock"
flock -n 9 || { echo 'A firmware compilation is already running' >&2; exit 1; }
if [[ -d "$root/$board" && ! -L "$root/$board" ]]; then
    python3 "$helper" verify "$board" "$root/$board"
    exit 0
fi
[[ ! -e "$root/$board" && ! -L "$root/$board" ]]
work=$(mktemp -d "$root/.build-XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
log="$root/$board-compile.log"
# Keep a copy of the caller's stderr before the compile block redirects it.
exec 3>&2
trap 'rc=$?; printf "Firmware compilation failed (exit %s); log: %s\n" "$rc" "$log" >&3; tail -50 "$log" >&3 || true' ERR
{
    git clone --quiet --local --no-hardlinks --no-checkout "$repo" "$work/kalico"
    git -C "$work/kalico" checkout --quiet --detach "$pin"
    [[ $(git -C "$work/kalico" rev-parse HEAD) == "$pin" ]]
    cd "$work/kalico"
    config="$cfgrepo/configuration/boards/$base/firmware.config"
    printf '%s  %s\n' "$sha" "$config" | sha256sum -c -
    cp "$config" .config
    if [[ "$board" == ldo-orbitool-o2s-t0 ]]; then
        sed -i 's/^CONFIG_USB_SERIAL_NUMBER="ldo-orbitool-o2s"$/CONFIG_USB_SERIAL_NUMBER="ldo-orbitool-o2s-t0"/' .config
    else
        # The user's no-relay build must not set PD14 during firmware startup.
        sed -i 's/^CONFIG_INITIAL_PINS="PD14"$/CONFIG_INITIAL_PINS=""/' .config
    fi
    make olddefconfig
    python3 "$helper" config "$board" .config
    mkdir "$work/result"
    cp .config "$work/result/firmware.config"
    make clean
    make -j2
    cp out/klipper.bin out/klipper.dict "$work/result/"
    python3 "$helper" report "$board" "$work/result"
    mv -T "$work/result" "$root/$board"
} >"$log" 2>&1
trap - ERR
echo "Candidate compiled: $root/$board"
