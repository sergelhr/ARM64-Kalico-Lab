# Phase 6A — on-device host validation

Evidence reported by owner on 2026-12-21, using Phase 5 image. This is a host-only test, not printer commissioning.

| Check | Result |
|---|---|
| CM5 boots Phase 5 ARM64 preview | Pass (owner report and review files present) |
| Kalico service | Active, host process running; intentionally halted without active printer.cfg |
| Moonraker | Active, Mainsail connection observed; Git update manager error still to investigate |
| RatOS Configurator | Active; Next.js 13.5.6 ready |
| Local Configurator HTTP | HEAD /configure returns HTTP 200 on loopback |
| Phase 5 review | configuration-audit.json and generated-configs.json present |
| Manta M8P v2.0 STM32H723 | USB enumerated (ttyACM0 at time of test) |
| Beacon Rev H | USB enumerated (ttyACM1 at time of test) |
| Orbitool O2S STM32F072 | USB enumerated (ttyACM2 at time of test) |

The listed MCU IDs include prior Klipper firmware identifiers. Enumerating USB does not establish protocol compatibility or require changing/flashing firmware. Actual device paths with unique identifiers remain local to the printer. Use persistent serial-by-id paths or verified RatOS aliases, not ttyACM numbering.

## Remaining checks

- Browser wizard rendering and safe read-only review generation on the booted host; HTTP 200 alone does not establish client-side behavior.
- Untruncated Moonraker update-manager errors and time synchronization. Service start timestamps appear in October; HTTP Date header reports December 21. Do not infer actual physical uptime from initial timestamps.
- Phase 6B offline compatibility of Kalico MCU firmware targets, Beacon extension and RatOS runtime extras. No flash, heater, motor, probe, or live config changes performed.
- Mechanical conversion and belt installation remain in progress.

Keep the preview isolated from physical activation. No active printer.cfg has been installed.
