# Phase 12 — OTA development (proposal and read-only inventory)

**Status:** architecture proposal and synthetic preflight tests only. No
OTA installer, partition conversion, image build or hardware qualification
has been completed. Phase 11.2 remains the working baseline.

## Objective

Avoid removing the microSD or reaching the RPIBOOT/USBOTG switches after the
printer is installed. Preserve the existing working machine and enable
reviewed, versioned updates with recovery and explicit operator approval.

## Two update tracks

1. **Reviewed component bundles.** For compatible changes to the lab's own
   software, stage signed, versioned artifacts, verify the installed baseline
   and manifest, retain a last-known-good copy of the exact affected files,
   and apply a bounded transaction. Never use a floating upstream Git ref or
   run an arbitrary downloaded installation script as root. The current
   image-managed Kalico adapter remains pinned.
2. **Full OS updates.** Use a designed and tested A/B layout with a persistent
   data partition. Raspberry Pi's documented bootloader tryboot mechanism
   can select a trial OS slot and revert on a subsequent normal reboot.
   Boot failure watchdog behavior, partition identifiers, data consistency,
   atomic metadata updates, interrupted updates and rollback must be tested
   on the CM5 before adding an install or commit command.

Recommended target storage: 128 GB high-endurance microSD; 64 GB is a
possible lower-capacity target only after sizing both root/boot slots,
persistent data, update staging and free-space margin. An existing single
root filesystem with free space is not an A/B layout. A migration from
Phase 11.2 may need one final physical card replacement or a separately
validated recovery boot path. Do not shrink a mounted ext4 root, convert
the active partition table remotely, or overwrite the running system with
a full image.

References:
- [Raspberry Pi config.txt — tryboot A/B boot](https://www.raspberrypi.com/documentation/computers/config_txt.html)
- [Raspberry Pi hardware — fail-safe OS updates](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html)

## Read-only discovery on the running printer

Run as pi using Python 3, not root. The inventory reads block topology,
root/boot filesystem capacity, the image revision, and available Raspberry
Pi boot metadata. It omits network settings, disk UUIDs and serial numbers.

    python3 release/phase12/preflight.py

Or transfer just preflight.py to the printer and run it from home.
No command downloads a payload, stops a service, writes storage, changes the
EEPROM, initiates a reboot, or communicates with MCU hardware. A missing
field is uncertainty, not an update authorization.

Offline tests:

    PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s release/phase12 -v

## Proposed persistent state

Preserve printer.cfg and generated configurations, macros and relevant
calibrations, Beacon model and mesh metadata, Mainsail settings and uploaded
files, network identity and credentials (kept private), and system identity.
Back up the full printer data and relevant system state off-device first.
Do not blindly overwrite newly generated RatOS.cfg or firmware requirements
when migrating versions. Persist configuration revisions across slots with
an explicit compatible schema; retain the old configuration on rollback.

## Acceptance before enabling OTA

- Authenticate release artifacts with an independently provisioned signing
  key, verify content hashes, reject wrong target/architecture/baseline,
  replay/downgrade and unsafe archives.
- Require idle printer, zero heater demand and a reviewed maintenance state
  before applying updates. No automatic movement, homing, heating or MCU
  flashing. Preserve Manta PD14 startup compatibility.
- Stage to inactive storage only; refuse unknown topology or mounted target.
- Validate a trial boot including LAN access, configurator, host runtime,
  MCU identity and safe service behavior before acceptance. Test automatic
  or externally recoverable reset on trial hangs; tryboot alone does not
  guarantee a reboot.
- Retain the prior bootable slot and recoverable config; verify power-loss,
  corrupted artifact, interrupted install and failed boot scenarios on
  spare media first.
- Allow a read-only Mainsail Update Manager status/check notification.
  Privileged install must require explicit authenticated local operator
  authorization (initially SSH). Do not expose an unauthenticated root
  update endpoint on the existing LAN wizard.
- No build or hardware update proceeds until authorized.
