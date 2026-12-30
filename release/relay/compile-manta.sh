#!/usr/bin/env bash
# Restore the original pinned RatOS Manta startup setting, in an isolated
# build. No hardware I/O, no installation, no change to wizard firmware cache.
set -Eeuo pipefail
export PATH=/usr/bin:/bin LC_ALL=C
[[ $(id -u) != 0 && $# == 3 ]] || {
    echo 'Usage: bash release/relay/compile-manta.sh KALICO_CHECKOUT RATOS_CONFIGURATOR_CHECKOUT NEW_OUTPUT_DIRECTORY' >&2; exit 2;
}
kalico=$(realpath "$1"); ratos=$(realpath "$2"); dest=$(realpath -m "$3")
[[ ! -e "$dest" && ! -L "$dest" && "$dest" != / && "$dest" != "$HOME" ]]
[[ "$dest/" != "$kalico/"* && "$dest/" != "$ratos/"* ]]
for cmd in git make arm-none-eabi-gcc arm-none-eabi-objcopy python3 sha256sum; do
    command -v "$cmd" >/dev/null || { echo "Missing tool: $cmd" >&2; exit 1; }
done
pin=d13618c659f49b1a9235c80a5b16fc4cc6967952
rpin=9a820c035a4f112a5c78087ab343b5523be62831
board=btt-manta-m8p-20
config_sha=4adf0591de2377981bee3c92c23ae2bac6c9a12fef5e23595dd8e19c0cd1ea7e
# Read the committed Kconfig, not an edited working tree.
[[ $(git -C "$kalico" rev-parse HEAD) == "$pin" && $(git -C "$ratos" rev-parse HEAD) == "$rpin" ]]
umask 077
mkdir -p "$(dirname "$dest")"
work=$(mktemp -d "$(dirname "$dest")/.manta-relay-build-XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/result"
git -C "$ratos" show "$rpin:configuration/boards/$board/firmware.config" > "$work/upstream.config"
printf '%s  %s\n' "$config_sha" "$work/upstream.config" | sha256sum -c -
grep -Fxq 'CONFIG_INITIAL_PINS="PD14"' "$work/upstream.config"
git clone --quiet --local --no-hardlinks --no-checkout "$kalico" "$work/kalico"
git -C "$work/kalico" checkout --quiet --detach "$pin"
cd "$work/kalico"
cp "$work/upstream.config" .config
make olddefconfig
make clean
make -j2
cp .config "$work/result/firmware.config"
cp out/klipper.bin out/klipper.dict "$work/result/"
python3 - "$work/result" <<'PY'
import hashlib,json, pathlib,re,sys
p=pathlib.Path(sys.argv[1]); config={}
for line in (p/'firmware.config').read_text().splitlines():
    if line.startswith('CONFIG_') and '=' in line:
        k,v=line.split('=',1)
        if k in config: raise ValueError('Duplicate symbol: '+k)
        config[k]=v.strip('"')
expected={'CONFIG_MACH_STM32H723':'y','CONFIG_MCU':'stm32h723xx','CONFIG_USB':'y','CONFIG_USBSERIAL':'y','CONFIG_USB_SERIAL_NUMBER':'btt-manta-m8p-20','CONFIG_INITIAL_PINS':'PD14'}
for k,v in expected.items():
    if config.get(k)!=v: raise ValueError('Unexpected '+k)
if int(config['CONFIG_FLASH_APPLICATION_ADDRESS'],0)!=0x08020000 or int(config['CONFIG_CLOCK_REF_FREQ'],0)!=25000000:
    raise ValueError('Wrong application address or reference clock')
if any(config.get(k)=='y' for k in ('CONFIG_USB_SERIAL_NUMBER_CHIPID','CONFIG_CANBUS','CONFIG_USBCANBUS','CONFIG_CANSERIAL')):
    raise ValueError('Unexpected transport')
d=json.loads((p/'klipper.dict').read_text()); version=d['version']; m=re.search(r'-g([0-9a-f]{7,40})$',version)
pin='d13618c659f49b1a9235c80a5b16fc4cc6967952'
if not m or not pin.startswith(m.group(1)) or d['config']['MCU']!='stm32h723xx' or d['config'].get('INITIAL_PINS')!='PD14' or not d.get('commands') or not d.get('responses'):
    raise ValueError('Unexpected dictionary')
blob=(p/'klipper.bin').read_bytes()
if not 1024<=len(blob)<=384*1024: raise ValueError('Invalid binary size')
report=dict(board='btt-manta-m8p-20',profile='restore-upstream-PD14',host_commit=pin,firmware_version=version,address='0x08020000',initial_pins='PD14',files={name:{'bytes':(p/name).stat().st_size,'sha256':hashlib.sha256((p/name).read_bytes()).hexdigest()} for name in ('firmware.config','klipper.bin','klipper.dict')},compiled=True,flash_authorized=False,hardware_tested=False)
(p/'candidate.json').write_text(json.dumps(report,indent=2)+'\n')
PY
mv -T "$work/result" "$dest"
cat "$dest/candidate.json"
printf '\nIsolated relay-restoration candidate: %s\nNo flash performed. Do not flash through the restored relay while power is unstable.\n' "$dest"
