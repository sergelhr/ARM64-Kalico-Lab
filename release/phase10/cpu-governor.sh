#!/bin/sh
# Apply only a kernel-advertised governor; no voltage/frequency overrides.
set -eu
for policy in /sys/devices/system/cpu/cpufreq/policy*; do
    [ -r "$policy/scaling_available_governors" ] || continue
    if grep -qw performance "$policy/scaling_available_governors"; then
        printf '%s\n' performance > "$policy/scaling_governor"
    fi
done
