# Phase 11.2 — same-machine backup migration and local build

The private maintenance branch retains the pinned Kalico source, upstream
RatOS Configurator and board firmware including Manta PD14. It includes the
Nginx reload retry, standard first-boot RatOS hotspot credentials, and
first-active-network-link systemd override validated on the V-Core 3.2H CM5.
The owner confirmed Heightmap and SAVE_CONFIG after fixing its malformed
autosave separators in 11.1. Voron and fresh hotspot boot remain unqualified.

## Build in the existing Ubuntu VM

```bash
git fetch origin kalico/phase-11.2
git worktree add --detach ~/RatOS-Kalico-phase11.2 FETCH_HEAD
cd ~/RatOS-Kalico-phase11.2
sudo -v
WORK="$HOME/RatOS-Kalico-builds/phase11.2-$(date +%Y%m%d-%H%M%S)"
bash release/build-local.sh --printer vcore \
  "$HOME/RatOS-Kalico-builds/base/input.img.xz" "$WORK"
xz -T2 -6 -c "$WORK/output.img" > "$WORK/RatOS-Kalico-Phase11.2-arm64.img.xz"
(cd "$WORK" && sha256sum RatOS-Kalico-Phase11.2-arm64.img.xz > RatOS-Kalico-Phase11.2-arm64.img.xz.sha256)
```

Allow at least 35 GiB of free space before the build. Specify `--printer voron`
for a Voron identity image; the migration tool below is V-Core-specific.
See the Phase 11 Windows 11 / Hyper-V guide for prerequisites and transfer.
No GitHub Actions build is needed.

## Restore an existing V-Core 3.2H after Save & Apply

Generate and apply the same printer/controller/toolboard selection first.
Use the known-good archive (for example
`RatOS-Kalico-11.1-backup.tar.gz`) containing `config/printer.cfg` and
`config/RatOS.cfg`. Keep the original backup. The migration tool does
not install the old RatOS.cfg or runtime, flash firmware, or move axes.

As user pi (not root):

```bash
M=/usr/local/share/ratos-kalico-release/release/full/migrate10d.py
/home/pi/klippy-env/bin/python "$M" ~/RatOS-Kalico-11.1-backup.tar.gz
```

Review the report, including any skipped settings or profiles. The tool
validates same-board serial identities and physical pin mapping, retains
new homing code, checks travel and mesh bounds, and validates the effective
configuration using the installed native parser. It preserves compatible
Beacon model/profile metadata in a correctly terminated SAVE_CONFIG block;
it does not invent missing mesh temperatures or probe methods.

With the printer idle and heaters off:

```bash
sudo systemctl stop klipper
/home/pi/klippy-env/bin/python "$M" ~/RatOS-Kalico-11.1-backup.tar.gz --apply
sudo systemctl start klipper
```

Verify Ready, temperatures/targets, effective directions and limits, model
and profile list, then load the intended saved mesh without movement.
Do not start a print solely based on restored data. Restore a profile only
for unchanged sensor, bed surface and mechanics. A new measured mesh may
be needed if the hardware has changed.

## Rollback

With Klipper stopped, run the same tool with
`--rollback /home/pi/ratos-11.2-migration-...` using the directory from
the **applied** report. It refuses to overwrite subsequent calibrations
or changes. Alternatively restore the original working image and backup.

## Qualification outstanding

Offline tests cover canonical autosave formatting, metadata preservation,
changed hardware rejection, and migration behavior. During the image
build an additional native parser test must pass. The built 11.2 image,
Wi-Fi-only and AP first startup, migration on the actual CM5, and full
print qualification are not yet validated. No credentials or live config
from the owner's backup are included in the distributable image.
