#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7i/validate.sh
for f in release/*.sh release/overlay/09-system-updates release/overlay/84-component-updates release/overlay/85-managed-kalico release/overlay/86-phase11-preview release/overlay/87-phase11_1 release/overlay/80-consolidated release/overlay/81-native-xy release/overlay/82-identity release/overlay/83-configurator-navigation release/lan/install.sh release/identity/repair.sh release/overlay/files/*.sh release/overlay/files/ratos-kalico-commissioning; do bash -n "$f"; done
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bash release/assemble-overlay.sh "$tmp"
cmp release/overlay/files/z-commissioning.cfg "$tmp/files/z-commissioning.cfg"
test -f "$tmp/files/consolidated/phase7h/patch_export.py"
cmp release/full/migrate10d.py "$tmp/files/consolidated/release/full/migrate10d.py"
cmp release/full/test_migrate10d.py "$tmp/files/consolidated/release/full/test_migrate10d.py"
cmp release/full/MIGRATION11_2.md "$tmp/files/consolidated/release/full/MIGRATION11_2.md"
cmp release/full/qualify.py "$tmp/files/consolidated/release/full/qualify.py"
cmp release/full/ratos_homing_phase10d.py "$tmp/files/consolidated/release/full/ratos_homing_phase10d.py"
cmp release/full/test_phase10d.py "$tmp/files/consolidated/release/full/test_phase10d.py"
cmp release/full/apply/worker.py "$tmp/files/consolidated/release/full/apply/worker.py"
cmp release/full/apply/first_apply.py "$tmp/files/consolidated/release/full/apply/first_apply.py"
cmp release/full/apply/install-image.sh "$tmp/files/consolidated/release/full/apply/install-image.sh"
bash -n release/full/apply/install-image.sh
test -x "$tmp/81-native-xy"
test -x "$tmp/82-identity"
test -x "$tmp/83-configurator-navigation"
test -x "$tmp/09-system-updates"
test -x "$tmp/84-component-updates"
test -x "$tmp/85-managed-kalico"
test -x "$tmp/86-phase11-preview"
test -x "$tmp/87-phase11_1"
cmp release/phase11_1/ssh-banner.sh "$tmp/files/consolidated/release/phase11_1/ssh-banner.sh"
sh -n release/phase11_1/ssh-banner.sh
test -z "$(SSH_CONNECTION=test sh -c '. ./release/phase11_1/ssh-banner.sh')"
cmp release/phase11_1/network.py "$tmp/files/consolidated/release/phase11_1/network.py"
cmp release/phase11/check-update.py "$tmp/files/consolidated/release/phase11/check-update.py"
cmp release/update-manager/patch.py "$tmp/files/consolidated/release/update-manager/patch.py"
cmp release/update-manager/launch.py "$tmp/files/consolidated/release/update-manager/launch.py"
cmp release/review/patch_endstops.py "$tmp/files/consolidated/release/review/patch_endstops.py"
cmp release/review/review-endstops.ts "$tmp/files/consolidated/release/review/review-endstops.ts"
cmp release/review/test-review-endstops.ts "$tmp/files/consolidated/release/review/test-review-endstops.ts"
cmp release/lan/navigation.py "$tmp/files/consolidated/release/lan/navigation.py"
cmp release/lan/ratos-kalico-lan.service "$tmp/files/consolidated/release/lan/ratos-kalico-lan.service"
grep -Fxq vcore "$tmp/files/ratos-kalico-identity-profile"
cmp release/identity/profile.py "$tmp/files/consolidated/release/identity/profile.py"
cmp release/lan/lan_identity.py "$tmp/files/consolidated/release/lan/lan_identity.py"
bash release/assemble-overlay.sh "$tmp/voron" voron
grep -Fxq voron "$tmp/voron/files/ratos-kalico-identity-profile"
cmp release/phase10/xy_review.py "$tmp/files/consolidated/release/phase10/xy_review.py"
cmp release/controls/firmware-catalogue.json "$tmp/files/consolidated/release/controls/firmware-catalogue.json"
cmp release/relay/enable-wizard-pd14.sh "$tmp/files/consolidated/release/relay/enable-wizard-pd14.sh"
cmp release/phase10/cpu-governor.sh "$tmp/files/consolidated/release/phase10/cpu-governor.sh"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s release/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s release/controls/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s release/full -p test_qualification.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s release/full/apply -p test_apply.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s release/full/apply -p test_first_apply.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s release/full -p test_phase10d.py -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s release/full -p test_migrate10d.py -v
echo 'Phase 11.2 private preview static validation passed; ARM64 image and physical validation pending.'
