# ARM64 Kalico Lab

Personal, unofficial experimental integration of **Kalico on ARM64** with MainsailOS and RatOS Configurator.

This repository documents a single owner's hardware and software experiments. It is not an official RatOS release, an official migration path, or a replacement for the upstream RatOS project. It does not represent the RatOS development team's direction or support commitments. The lab is not intended to split the community or compete with upstream development.

## Current status

The initial source snapshot is based on the locally built 11.2 development baseline. The independent lab repository has a new Git history, retains the original license and source attribution, and contains no automatic GitHub Actions build workflows.

- ARM64 base: MainsailOS 3.0.2 (Debian 13 Trixie).
- Firmware host and supported board builds: pinned [Kalico](https://github.com/KalicoCrew/kalico), replacing Klipper in this experimental image.
- Configuration: pinned RatOS Configurator and compatibility adaptations, not a rewrite.
- Includes Mainsail, Moonraker, Beacon integration, KlipperScreen, and local build scripts.
- Network setup, first-boot hotspot, persistent configuration saving and firmware identification are part of the development baseline.
- Unique Beacon Rev H USB discovery was added during import, with offline tests for missing, multiple and incorrect devices. The changed source has not yet been rebuilt or validated on physical hardware.

The original 11.2 image build completed successfully. That image predates the independent-repository cleanup and is not equivalent to a hardware-qualified build of this repository. Long-duration printing, every catalogue board, and other printer configurations remain unqualified.

## Tested hardware

Earlier commissioning observations apply to one custom **Rat Rig V-Core 3.2H Hybrid 400**.

| Component | Test machine |
| --- | --- |
| Host | Raspberry Pi Compute Module 5, 8 GB RAM, AArch64 |
| Mainboard | BIGTREETECH Manta M8P V2.0 (STM32H723) |
| Toolboard | LDO Orbitool O2s (STM32F072), USB |
| Motion | Hybrid CoreXY, four XY and three Z motors, TMC2209 |
| Extruder | Orbiter 2.5 |
| Hotend | Phaetus Rapido 2 UHF, PT1000 |
| Z probe | Beacon Rev H USB, Contact and Proximity |
| Filament sensor | Orbiter Smart Filament Sensor v2 |
| Display | BTT HDMI7 with KlipperScreen |

The earlier commissioning work included firmware identification, cold startup, heater PID regulation, fan/tachometer checks, XY homing and Z movement, Beacon Contact calibration and Proximity readings, Z-tilt and a saved bed mesh. These observations are not a complete print qualification or a test of every feature. The Voron 2.4 350 profile has not been physically qualified.

See [tested hardware, settings and commissioning evidence](release/phase11/TESTED-HARDWARE.md). Machine-specific overrides, relay startup pins, heater and motor settings must not be copied blindly.

## Build your own ARM64 image

The current build method uses a dedicated Ubuntu Linux machine or a Windows 11 Hyper-V Ubuntu VM. No GitHub Actions are required.

- [Windows 11 and Ubuntu VM build guide](release/phase11/BUILD-WINDOWS-11.md)
- [Local build and commissioning instructions](release/README.md)
- [Configuration migration and rollback guide](release/full/MIGRATION11_2.md)
- [Version pins](phase1/overlay/files/versions.env)

A local build requires a verified original ARM64 MainsailOS image, Docker, QEMU ARM64 emulation, Git, Bash, Python 3 and sufficient disk space (at least 35 GiB free; 50 GiB or more recommended).

From the repository root, offline source validation is available:

```bash
bash release/validate.sh
```

The image build is a separate, explicit command:

```bash
bash release/build-local.sh --printer vcore /path/to/verified-input.img.xz /path/to/new-empty-build-directory
```

The historical source directories are retained because the consolidated build scripts depend on them. Their presence does not imply that every historical procedure is recommended for current installations.

## Experimental use

This is a commissioning and development project, not a production-ready distribution. Verify actual wiring, device identities, motor directions, heater protection and travel limits before activation. Do not expose the local configuration interface to the public internet; the standard setup hotspot credentials are public and the LAN wizard is intended for a trusted network.

Report lab-specific issues here rather than treating them as upstream RatOS or Kalico bugs. Please reproduce a suspected upstream issue against its original supported environment before reporting it upstream.

## Upstream projects and licensing

The upstream projects deserve full credit for their work and provide their own documentation and support independently of this lab.

- [RatOS](https://github.com/Rat-OS/RatOS) — original distribution and project.
- [RatOS Configurator](https://github.com/Rat-OS/RatOS-configurator) — configuration wizard, catalogue and printer configuration ecosystem.
- [RatOS documentation](https://os.ratrig.com/) — upstream installation and commissioning guidance.
- [Kalico](https://github.com/KalicoCrew/kalico) — independently maintained Klipper fork used in this experiment.
- [Klipper](https://github.com/Klipper3d/klipper) — upstream firmware project from which Kalico derives.
- [MainsailOS](https://github.com/mainsail-crew/MainsailOS), [Mainsail](https://github.com/mainsail-crew/mainsail), [Moonraker](https://github.com/Arksine/moonraker).
- [Beacon Klipper integration](https://github.com/beacon3d/beacon_klipper), [KlipperScreen](https://github.com/KlipperScreen/KlipperScreen), [CustoPiZer](https://github.com/OctoPrint/CustoPiZer).

The original [GPLv3 license](LICENSE) is preserved. Individual upstream components retain their applicable licenses and notices.

**Independent personal project. No affiliation, endorsement or official support from the RatOS team is implied.**
