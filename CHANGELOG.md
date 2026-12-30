# ARM64 Kalico Lab changelog

This log describes the personal, unofficial ARM64 lab, not releases of RatOS, Kalico or MainsailOS. See the [README](README.md) for upstream credits and the qualification scope.

## Public source snapshot — 30 December 2026

- Imported the locally built Phase 11.2 development baseline into an independent repository with a new Git history.
- Added unique Beacon Rev H USB discovery and offline identity tests; these post-import changes still require a fresh image build and physical validation.
- Documented the tested V-Core 3.2H Hybrid 400 hardware, Windows 11 / Ubuntu VM build process, and original 11.2 Mainsail screenshots.
- Removed unrelated upstream website, obsolete Bullseye image-build scaffold, old CI/funding metadata and sponsorship graphics from the active tree. Preserved original licensing and attribution, lab-specific overlays, tests and build scripts.
- Adapted contribution guidelines and issue templates for lab-specific reports. No automatic CI builds.

## Phase 11.2 — development baseline

- MainsailOS 3.0.2 (Debian 13 Trixie, ARM64) with pinned Kalico and RatOS Configurator integration.
- Network configuration, first-boot setup hotspot, LAN Configurator access and SSH welcome banner.
- Configuration migration and rollback guidance, including Beacon model and bed mesh metadata handling.
- Original 11.2 ARM64 image built locally and exercised on the owner's CM5-based V-Core 3.2H. This is not a complete print qualification.

## Phases 10–11 — commissioning and integration

- Native Hybrid CoreXY motion configuration, Z-hop compatibility, printer identity, Configurator navigation and updated user-space components.
- Image-managed pinned Kalico entry in Update Manager, persistent configuration saving and supported USB firmware identification/flashing.
- Calibration migration support and board-selection review corrections.

## Earlier development stages

- Initial ARM64 image, host integration and staged RatOS compatibility work.
- Firmware identification, selected USB board compilation and isolated commissioning procedures.
- Individual heater/fan regulation, axis movement, homing, Beacon calibration and mesh observations on the reference machine.

See [tested hardware](release/phase11/TESTED-HARDWARE.md), [local commissioning](release/README.md) and [migration](release/full/MIGRATION11_2.md) for details. Other printer configurations and long-duration printing remain unqualified.
