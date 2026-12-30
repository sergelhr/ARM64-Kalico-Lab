#!/usr/bin/env bash
# Run only on Ubuntu VM, unprivileged. Downloads two pinned sources, builds
# candidate files, and never opens a serial port or invokes a flash target.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$here/../phase1/overlay/files/versions.env"
source "$here/../phase2/overlay/files/configurator.env"
[[ "$(id -u)" != 0 && $# == 1 ]] || { echo 'Usage: bash phase7e/compile-candidates.sh NEW_EMPTY_DIRECTORY'; exit 2; }
dest=$(realpath -m "$1")
[[ "$dest" != / && "$dest" != "$HOME" && "$dest" != "$here" ]]
mkdir -p "$dest"
[[ -z "$(ls -A "$dest")" ]]
for command in git make arm-none-eabi-gcc arm-none-eabi-objcopy python3; do
    command -v "$command" >/dev/null || { echo "Missing tool: $command"; exit 1; }
done
git clone --branch "$KALICO_BRANCH" --single-branch "$KALICO_REPO" "$dest/kalico"
git -C "$dest/kalico" checkout --detach "$KALICO_COMMIT"
git clone --filter=blob:none --no-checkout --branch "$CONFIGURATOR_BRANCH" --single-branch "$CONFIGURATOR_REPO" "$dest/configurator"
git -C "$dest/configurator" sparse-checkout set --no-cone \
    /configuration/boards/btt-manta-m8p-20/firmware.config \
    /configuration/boards/ldo-orbitool-o2s/firmware.config
git -C "$dest/configurator" checkout --detach "$CONFIGURATOR_COMMIT"
[[ "$(git -C "$dest/kalico" rev-parse HEAD)" == "$KALICO_COMMIT" && "$(git -C "$dest/configurator" rev-parse HEAD)" == "$CONFIGURATOR_COMMIT" ]]
cd "$dest/kalico"
for board in btt-manta-m8p-20 ldo-orbitool-o2s-t0; do
    base=${board%-t0}
    out="$dest/$board"
    mkdir "$out"
    config="$dest/configurator/configuration/boards/$base/firmware.config"
    case "$board" in
      btt-manta-m8p-20) sha=4adf0591de2377981bee3c92c23ae2bac6c9a12fef5e23595dd8e19c0cd1ea7e;;
      ldo-orbitool-o2s-t0) sha=4bbc7bb6d7c443fedebee8d40749a8afc68bab1da48759d7672ae5a9917fe673;;
    esac
    printf '%s  %s\n' "$sha" "$config" | sha256sum -c -
    cp "$config" .config
    if [[ "$board" == ldo-orbitool-o2s-t0 ]]; then
        sed -i 's/^CONFIG_USB_SERIAL_NUMBER="ldo-orbitool-o2s"$/CONFIG_USB_SERIAL_NUMBER="ldo-orbitool-o2s-t0"/' .config
    fi
    make olddefconfig 2>&1 | tee "$out/configure.log"
    python3 "$here/check_compile.py" config "$board" .config
    cp .config "$out/firmware.config"
    make clean
    make -j4 2>&1 | tee "$out/compile.log"
    cp out/klipper.bin out/klipper.dict "$out/"
    python3 "$here/check_compile.py" report "$board" "$out"
done
echo "Both candidate compilations passed: $dest"
echo 'These files are not authorized for flashing. Review hardware/protocol first.'
