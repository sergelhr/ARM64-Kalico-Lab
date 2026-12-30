# Restore the same V-Core 3.2H after Phase 10D

This standalone Python script is added to the Phase 10D repository **without
requiring a new image build**. It works after Save & Apply has activated the
same Manta M8P v2 + Orbitool O2s + Beacon machine. It is not a first-activation
shortcut, a Voron migration, or a full system clone.

## Backup before replacing the old image

On the old Pi (idle, no print):

    tar -czf ~/RatOS-Kalico-backup.tar.gz -C ~/printer_data config

Copy it to the PC, keep the old card/image, and copy the archive back to the
new Pi after the new image's first Save & Apply. Do not copy the old host
runtime, systemd units, or approval manifests. The migration reads only the
regular `config/RatOS.cfg` and `config/printer.cfg` entries without extracting
archive paths or following archive symlinks. The older original RatOS backup
with external includes is not the expected input; use the **current** Phase
10C backup.

## Preview then restore (on new Pi)

Copy `release/full/migrate10d.py` to `~/migrate10d.py` (for example via SCP).
Run with the installed Klippy Python, as pi:

    ~/klippy-env/bin/python ~/migrate10d.py ~/RatOS-Kalico-backup.tar.gz

The preview compares USB identities, motor pin aliases/polarity, microsteps,
heater and temperature sensor wiring and sensor types. The old regular file
and native SAVE_CONFIG precedence are respected. It validates the exact
Phase 10D host module, computes the effective config and compares it against
the installed native Kalico parser offline. It prints a JSON report, including
`review_required`, and creates a directory containing the before/candidate
files and checksums. Inspect the report first. Native parsing is not hardware
qualification or proof the bed/model are still mechanically unchanged.

For this machine expect Y=348 mm, the restored Y/Y1 polarity, Z-tilt points,
mesh bounds/profile and the existing tuned PID values. Check that the hotend
fan maximum remains 0.5 and z_hop remains 15; the script never restores the old
zero hop. If a hardware identity doesn't match or a geometry does not fit,
stop and inspect the backup/profile, not the software guard.

If the report is correct and the printer is idle and cold:

    sudo systemctl stop klipper
    ~/klippy-env/bin/python ~/migrate10d.py ~/RatOS-Kalico-backup.tar.gz --apply
    sudo systemctl start klipper

The script itself never controls services, flash, heat or movement. It writes
only printer.cfg atomically with a checksum-bound backup; RatOS.cfg and all
runtime files remain untouched. After start check Ready, cold temperatures,
actual endstops, directions, actual probe/model, Z tilt and the restored mesh
in Mainsail before printing. If configuration parsing/startup fails, roll back.

## Rollback

The apply command prints the actual directory, for example
`/home/pi/ratos-10d-migration-...`. Substitute that exact apply directory:

    sudo systemctl stop klipper
    ~/klippy-env/bin/python ~/migrate10d.py --rollback ~/ratos-10d-migration-XXXX
    sudo systemctl start klipper

Rollback requires the migrated configuration and generated file to still
match their recorded hashes, to avoid destroying later calibrations. If you
have changed them since migration, retain them and compare the before file
manually. Keep the separately backed-up old SD/eMMC image.

## Intentionally not imported

Custom macro G-code, startup pin firmware settings, relay/UPS, safety limits
that would expand newly qualified travel, MCU/host paths and arbitrary files
are never restored. `ratos-variables.cfg` is retained in the archive but not
copied wholesale (it can contain stale offsets/filament state). Webcam/HDMI
settings and Moonraker/theme files are outside this migration; restore only
necessary settings separately. Unrecognized or conflicting profiles and fan
wiring changes require individual review. Values such as saved model offset,
mesh and PID are appropriate only if the physical printer is unchanged.

## Offline regression tests

    python3 -m unittest discover -s release/full -p test_migrate10d.py -v

Tests use synthetic flattened Phase 10C and Phase 10D configurations; there is
no live SD card or current machine archive in the build workspace. The real
native parser check is performed by preview on the Pi (no MCU I/O).
