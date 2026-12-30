# RatOS-Kalico — Phase 1 (host integration)

**Experimental host-only image. Not a complete RatOS distribution and not a
printing release.** No printer configuration or MCU flash is supplied.

## Architecture

This branch preserves the imported RatOS CustomPiOS image builder, including
the earlier Trixie fixes. The new, independent pipeline instead modifies the
official prebuilt MainsailOS 3.0.2 Raspberry Pi ARM64 image using CustoPiZer,
the same customization framework used to build MainsailOS 3.x. This avoids
installing Moonraker, Mainsail, Sonar, Crowsnest and nginx twice.

- Base: MainsailOS 3.0.2, Debian Trixie ARM64; release asset SHA-256 verified
  against GitHub release metadata.
- Kalico: main commit d13618c659f49b1a9235c80a5b16fc4cc6967952, selected as a
  fixed integration baseline, not represented as a stable release.
- Keep /home/pi/klipper, /home/pi/klippy-env, klipper.service, existing
  Moonraker socket and first-boot rename machinery.
- Clone Kalico at the pinned commit, reinstall its own Python requirements,
  verify dependency consistency and Python imports. Native C helper compilation
  is deferred to the actual Raspberry Pi.
- Keep existing Moonraker configuration; append one firmware pin; fail if an
  existing policy would be overwritten.
- Retain the Crowsnest and Sonar shipped in the release image. No duplicate
  camera/network services are installed.
- No printer.cfg, no board firmware build/flash, no movement or heating.
- The provenance manifest is /etc/ratos-kalico-build.

## Validation and building

Run `bash phase1/validate.sh` for shell syntax checks, manifest checks and
the Moonraker config unit tests. The Phase 1 workflow runs static checks on
`kalico/phase-1` pushes. To explicitly authorize an image build, push the
reviewed commit to `kalico/build-phase-1` (not to the original RatOS forks).
The workflow also supports manual dispatch with build_image=true once the
workflow exists on the default branch. The current imported default branch
is not changed by Phase 1. Private Actions jobs may consume included minutes
or billable usage; image artifacts are retained for five days.

Use the output only on spare media and initially with printer power outputs
disconnected. Verify the image checksums, first boot and account rename,
Mainsail, Moonraker API, firmware origin and pinned commit, and service logs.
An unconfigured Klipper/Kalico error is expected until a real printer
configuration is validated. Do not bypass missing sensor/endstop faults.

## Configurator retention: Phase 2 compatibility gate

Do not invoke the unmodified RatOS installer/doctor/update on this image.
RatOS Configurator v2.1.x includes its own configuration tree and its
klipper-fork-migration.sh enforces Rat-OS/klipper and ratos/v2.1.x. Its
Moonraker configuration pins the RatOS firmware commit, while its deployment
workflow packages the Next.js application and CLI separately.

Port the Configurator monorepo in a separate project-local source tree or
patch series, preserving its original license and source history. Keep its
UI and CLI, adapt firmware origin/pin/branch validation, build deployment,
review Python extensions and RatOS-specific firmware changes, and test
configuration generation and diagnostics before activating it. The original
RatOS forks remain read-only for this project.

Target printer acceptance matrix (not validated):

| Printer | Required checks |
| --- | --- |
| Voron 2.4 350 | specific controller/toolboard, USB transport, endstops, probe, quad gantry leveling, thermal protection |
| Rat Rig V-Core 3.2H 400 | exact hybrid kinematics and matched hardware profile, controller/toolboard and transport, homing, calibration, thermal protection |

Never silently substitute CoreXY settings for the hybrid printer. Collect
each printer's current hardware/configuration before preparing a flashable
MCU or runnable configuration. KlipperScreen, Beacon and other add-ons will
be explicitly integrated and tested in subsequent phases.

## Upstream references

- [MainsailOS 3.0.2 source](https://github.com/mainsail-crew/MainsailOS/tree/3.0.2)
- [MainsailOS release](https://github.com/mainsail-crew/MainsailOS/releases/tag/3.0.2)
- [Kalico pinned commit](https://github.com/KalicoCrew/kalico/commit/d13618c659f49b1a9235c80a5b16fc4cc6967952)
- [Kalico migration notes](https://github.com/KalicoCrew/kalico/blob/main/docs/Migrating_from_Klipper.md)
- [CustoPiZer action](https://github.com/OctoPrint/CustoPiZer/tree/2a524de72cb59a3339d1ab3e068e19d71c276c10)
- [Moonraker configuration reference](https://moonraker.readthedocs.io/en/latest/configuration/)

The image and firmware are pinned; the CustoPiZer container tag is currently
main (mutable), as in the upstream build. Pin its container digest before
calling the image build reproducible. The full image build and physical
printer operation are not established by static validation.
