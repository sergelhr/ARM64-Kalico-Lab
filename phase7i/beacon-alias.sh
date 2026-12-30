#!/usr/bin/env bash
# Exact verified device only. No reflash or serial connection.
set -Eeuo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source_file="$here/overlay/files/99-ratos-kalico-beacon.rules"
rule=/etc/udev/rules.d/99-ratos-kalico-beacon.rules
shopt -s nullglob
ids=(/dev/serial/by-id/usb-Beacon_Beacon_RevH_*-if00)
[[ ${#ids[@]} == 1 ]] || { echo 'Exactly one Beacon Rev H USB device required' >&2; exit 1; }
id=${ids[0]}
manifest=/etc/ratos-kalico-build
[[ "$(id -un)" == pi ]]
grep -Fxq 'PHASE7H_STATUS=export-installed-review-only' "$manifest"
grep -Fxq 'RATOS_BEACON_LIVE_LOAD=blocked' "$manifest"
for cfg in /home/pi/printer_data/config/{printer,RatOS}.cfg /var/lib/ratos-kalico-preview/config/{printer,RatOS}.cfg; do
    [[ ! -e "$cfg" && ! -L "$cfg" ]]
done
[[ -L "$id" && -c "$id" ]]
device=$(readlink -e "$id")
[[ "$device" =~ ^/dev/ttyACM[0-9]+$ ]]
props=$(udevadm info --query=property --name="$device")
grep -Fxq 'ID_VENDOR_ID=04d8' <<<"$props"
grep -Fxq 'ID_MODEL_ID=e72b' <<<"$props"
serial=${id##*RevH_}
serial=${serial%-if00}
[[ -n "$serial" ]]
grep -Fxq "ID_SERIAL_SHORT=$serial" <<<"$props"
if [[ -e /dev/beacon || -L /dev/beacon ]]; then
    [[ -L /dev/beacon && "$(readlink -e /dev/beacon)" == "$device" ]] || {
        echo 'Conflicting /dev/beacon; no alias changed' >&2; exit 1;
    }
fi
if [[ -e "$rule" || -L "$rule" ]]; then
    [[ -f "$rule" && ! -L "$rule" && "$(stat -c '%u:%a' "$rule")" == 0:644 ]] && cmp -s "$rule" "$source_file" || {
        echo 'Existing Beacon rule differs; no rule overwritten' >&2; exit 1;
    }
else
    sudo install -o root -g root -m 0644 "$source_file" "$rule"
    sudo udevadm control --reload-rules
fi
if [[ ! -L /dev/beacon ]]; then
    sudo udevadm control --reload-rules
    sudo udevadm trigger --action=change --subsystem-match=tty --sysname-match="${device##*/}"
    sudo udevadm settle --timeout=10
fi
[[ -L /dev/beacon && "$(readlink -e /dev/beacon)" == "$device" ]]
printf 'Beacon alias matches %s; persistent rule verified. No serial I/O.\n' "$device"
