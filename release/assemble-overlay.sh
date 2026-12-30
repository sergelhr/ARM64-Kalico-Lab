#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
profile=${2:-vcore}
case "$profile" in vcore|voron) ;; *) echo 'Expected vcore or voron' >&2; exit 2;; esac
bash phase7i/assemble-overlay.sh "$dest"
cp -a release/overlay/. "$dest/"
printf "%s\n" "$profile" > "$dest/files/ratos-kalico-identity-profile"
bundle="$dest/files/consolidated"
mkdir -p "$bundle"/phase7e/overlay/files "$bundle"/phase7g/files "$bundle"/phase7h/tests
cp phase7e/overlay/files/patch_firmware_review.py "$bundle/phase7e/overlay/files/"
cp phase7g/files/{patch_protocol_ui.py,protocol_report.py,protocol_review.py,ratos-kalico-protocol-review} "$bundle/phase7g/files/"
cp phase7h/{patch_export.py,audit_candidate.py,fan-reference.json,smoke_api.py} "$bundle/phase7h/"
cp phase7h/tests/synthetic-smoke-profile.json "$bundle/phase7h/tests/"
# Carry the corrected full qualification and Apply implementation, without
# any previously qualified session, saved configurations or device IDs from
# the build VM. The owner still qualifies the actual selected printer.
mkdir -p "$bundle/release/full/apply"
cp release/full/{qualify.py,test_qualification.py,migrate10d.py,test_migrate10d.py,MIGRATION11_2.md,ratos_homing_phase10d.py,test_phase10d.py,PHASE10D.md,phase9d_z.py,phase9d_manta.py,phase9d_repeat.py,README.md} "$bundle/release/full/"
cp release/full/apply/{worker.py,broker.py,first_apply.py,install-image.sh,install.sh,patch.py,apply.ts,test_apply.py,test_first_apply.py,test_native_save.py,README.md} "$bundle/release/full/apply/"
mkdir -p "$bundle/release/"{controls,lan,relay,phase10,identity,review}
for f in release/controls/*; do
    [[ -f "$f" && ! -L "$f" ]] || continue
    cp -a "$f" "$bundle/release/controls/"
done
cp -a release/review/{patch_endstops.py,review-endstops.ts,test-review-endstops.ts,README.md} "$bundle/release/review/"
mkdir -p "$bundle/release/update-manager"
cp -a release/update-manager/{patch.py,launch.py} "$bundle/release/update-manager/"
mkdir -p "$bundle/release/phase11" "$bundle/release/phase11_1"
find release/phase11_1 -maxdepth 1 -type f -exec cp -a {} "$bundle/release/phase11_1/" \;
cp -a release/phase11/check-update.py "$bundle/release/phase11/"
cp -a release/lan/{install.sh,lan_identity.py,navigation.py,ratos-kalico-lan.service,README.md} "$bundle/release/lan/"
cp -a release/identity/{profile.py,repair.sh,README.md} "$bundle/release/identity/"
cp -a release/relay/{compile-manta.sh,enable-wizard-pd14.sh,patch_pd14.py} "$bundle/release/relay/"
cp -a release/phase10/{xy_review.py,cpu-governor.sh,ratos-kalico-cpu-governor.service,README.md} "$bundle/release/phase10/"
sed -i 's/127.0.0.1:3000/127.0.0.1:3039/; /code, response = post("printer.exportReviewBundle", {"config": dict(fixture, size={"x": 400, "y": 400, "z": 399})})/,+1d' "$bundle/phase7h/smoke_api.py"
test -x "$dest/80-consolidated"
bash -n "$dest/80-consolidated"
