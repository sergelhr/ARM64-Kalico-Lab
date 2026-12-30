# Qualified Save & Apply — first live cold startup

## Phase 10B fresh image

The full wizard button and first-activation socket are built into the image.
After configuring the direct LAN proxy, select the reviewed V-Core
profile and click Save & Apply with heater, motor and relay outputs
physically isolated and stable independently protected power. The broker
performs the private qualification and native include comparison before
activating; no SSH qualification, report upload or UI rebuild is required.
Allow several minutes. On failure check the saved session and Apply systemd
journal; failed preparation is retained for inspection and an existing
configuration is never overwritten automatically. No physical motion, heating
or homing test is performed. Incremental instructions below apply to older images.

This incremental installer uses the operator's **actual passed** full-startup
session, not a fixture or a copied report from another image. It installs the
qualified full RatOS runtime and a Save & Apply button. It neither activates
the printer nor runs a firmware update during installation.

Scope: the exact saved V-Core 3.2H 400 / Manta M8P v2 / Orbitool O2s T0
configuration that passed eight cold observations with the pinned Kalico and
RatOS versions. The existing Save and Download actions remain available for
both supported printers. A different configuration can be saved but cannot
be applied by this first-activation release. A new qualifying startup is
required for changes. No firmware, relay or UPS behavior is changed.

Phase 9C: use a new passing cold qualification with the patched fastconfig.
The private approval now includes a hashed flat effective baseline and a
generated/personal split. The installer natively compares the split with
that baseline. User and calibration defaults live in printer.cfg, so the
normal native SAVE_CONFIG command can update them without modifying RatOS.cfg.
It does not move or overwrite calibrations on a previously applied printer;
keep that printer's working files and do not rerun this first-install step.

## Install on the existing CM5

Keep the qualifying session and saved configuration. Normal Klipper must be
stopped and disabled at boot. The direct LAN HTTP proxy from
release/lan/install.sh must already be installed. Run as pi:

    bash ~/ratos-apply/install.sh /home/pi/ratos-full-x2tk6tfy

Use the actual successful session path if it differs. The installer preserves
the original Configurator build, checks actual source/config/extension
hashes, prepares the live runtime, compares the native parsed include layout,
rebuilds the Configurator, and smoke-tests only rejected HTTP/socket requests.
If it fails, it restores the prior Configurator. It does not rebuild the image.

Go to http://ratos-kalico.local/configure/wizard (or the printer IP). No browser login is required on Phase 11.
Select the exact same printer, board, toolboard, and settings. Click **Save &
Apply**, explicitly confirm physical output isolation and stable independent
supply/protection, and wait. Do not reconnect heaters, motors or the relay
control signal during this test. Manta's existing PD14 startup firmware is
unchanged. No terminal authorization or SSH tunnel is used for the button.

The action saves a new snapshot, compares both selected settings and generated
file contents to the qualified source (ignoring export time), then backs up
existing live configuration files and installs the exact effective config
with only the three private session paths replaced. The approved effective
body is installed as RatOS.cfg and printer.cfg includes it, with space for
future user overrides. Original generated files, including their template
includes, remain in the saved review JSON; the live body is intentionally
flattened to retain the exact tested overrides and compatibility changes. The
original guarded /home/pi/klipper tree remains intact. A separate persistent
qualified runtime and Linux MCU are used by the normal Klipper service and
Moonraker socket. Thus firmware/host updates are not applied automatically
to the qualified runtime; future update integration is a separate task.

The broker shares the firmware lock, only accepts the saved snapshot ID and
explicit confirmation, performs all user-file writes as pi, and can only
start/stop the fixed services. It refuses to interrupt a running printer.
During activation, it starts real Kalico and checks native Ready plus eight
cold sensor observations, both MCU identities, zero heater targets and
powers, and unhomed axes. On startup failure it stops the live services and
restores the original files without restarting the old printer. If stopping
fails, it retains the backup rather than modifying files under active Klippy.
An interrupted transaction retains its pending marker and backup.

The broker leaves Klipper active on success but boot autostart remains disabled.
See Mainsail and ~/ratos-kalico-live/live-startup.json. A later successful
activation is intentionally not permitted through the wizard without another
qualification. Physical movement, heating, homing, Beacon calibration,
printing and operational RatOS postprocessing remain unqualified. Do not
command these during the cold observation or until individually commissioned.

## Recovery

If a successful first activation needs to be undone, stop both services and
restore the backup as pi. This does not start the prior printer:

    sudo systemctl stop klipper.service ratos-kalico-host-mcu.service
    python3 /usr/local/share/ratos-kalico-apply/worker.py restore

To return to the original guarded runtime, additionally disable the Apply
socket and remove only the installed drop-in, then reload systemd; the old
UI/build backup printed at install remains available:

    sudo systemctl disable --now ratos-kalico-apply.socket
    sudo rm /etc/systemd/system/klipper.service.d/95-ratos-kalico-qualified.conf
    sudo systemctl daemon-reload

The first activation's pre-existing configs (if any) are retained in
~/ratos-kalico-live/backup-*. Do not delete the original qualification session
until the activation has been independently verified.

## Local checks

    python3 release/full/apply/test_apply.py -v
    bash -n release/full/apply/install.sh

These tests exercise snapshot binding, cold guards, request validation, path
substitution, backups and rollback, mocked service sequencing and UI patch
anchors. They do not prove the real Next build or the real normal service
startup; the CM5 installer and the operator's actual first click do that.
