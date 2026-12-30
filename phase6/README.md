# Phase 6 — V-Core 3.1 to 3.2H conversion: commissioning preparation

Status: **provisional, mechanical conversion in progress; not hardware validated**.
The owner is still converting the V-Core 3.1 into a 3.2H 400, and needs to install and test the belt drives. The supplied configuration is a rough interim version, not an operating reference machine. Phase 5 remains a read-only preview. Do not enable active configuration saving, flashing, motion, probing or heating on the strength of this audit.

## Offline backup comparison

The owner supplied a configuration archive with printer.cfg, RatOS.cfg, saved variables, service settings and historical snapshots. The archive, service configuration, saved variables and any credentials are intentionally not committed. The following is a selected comparison of the current text against the Phase 5 profile, not a physical wiring verification.

| Axis | Configured slot | Step / direction / enable / UART |
|---|---|---|
| X | 1 | PE6 / PE5 / PC14 / PC13 |
| Y | 2 | PE2 / PE1 / PE4 / PE3 |
| Y1 | 4 | PB4 / PB3 / PB6 / PB5 |
| X1 | 5 | PG13 / PG12 / PG15 / PG14 |
| Z | 6 | PG9 / PD7 / PG11 / PG10 |
| Z1 | 7 | PD4 / PD3 / PD6 / PD5 |
| Z2 | 8 | PC7 / PC8 / PD2 / PC6 |

All seven assignments match Phase 5; slot 3 is unused by motion axes. All seven configured TMC2209 drivers are 1.1 A, 64 microsteps. XY rotation distance 40 mm; Z 4 mm. Effective directions: X and X1 non-inverted, Y inverted, Y1 non-inverted, all Z inverted. These are configuration observations, pending actual motor wiring and motion checks.

- Physical X endstop: toolboard_t0:PA2; Y: PF3. No pull-up/inversion markers in the generated endstop values. Verify polarity and mounting. Home Y first in current macro variables.
- Toolboard O2S USB, TMC2240 UART PC13, extruder motor step PB3 / dir PB4 / enable !PC14, 0.707 A. Current backup identifies Orbiter 2 and uses rotation distance 4.63; Phase 5 adds Orbiter 2.5 with nominal 4.69 and required 12000-ohm TMC2240 rref. Final extruder selection and calibration pending.
- Backup identifies Rapido Plus UHF template; user intends Rapido 2 UHF PT1000. Heater PB9, thermistor PA1, 2200-ohm pull-up, max_power 0.995 and 0.01 s PWM in prior configuration. Preserve O2S protection settings; qualify exact hotend and thermal limits before heating.
- Smart filament sensor: PA8 switch and PA9 button; ADXL345 toolboard SPI1, CS PA4.
- Part fan uses PB0 PWM, PB14 enable and PA14 tachometer. User override moves hotend fan from Manta PF9 to inverted toolboard PB15 with PB12 tachometer. Verify fan voltage, header and polarity independently.
- User config has a temporary bench override for Generic 3950 bed sensor with min_temp -150. Do not carry this override into a live config or disable thermal protections. Phase 5 minimum is 0; final safe settings require connected, correctly identified sensor.
- User override defines printer_power output PD14, value and shutdown_value both 1, plus custom shutdown macros. Keep these out of any automatic deployment until power wiring, relay polarity and safe failure behavior are established.
- The SAVE_CONFIG block contains historical extruder and bed PID values but no Beacon model/offset calibration. Recalibrate only after mechanical and thermal commissioning. Beacon section is included via the upstream templates, not direct in the archive; Beacon and remaining RatOS runtime extras are not qualified on Kalico.
- MCU path aliases in the backup use /dev/RatOS/ conventions; these do not prove actual device enumeration on the new OS. Check USB enumeration and udev mapping on the CM5 before connecting a live configuration. Do not overwrite Moonraker settings with the old file; its update managers refer to the prior software stack.

## Commissioning gates

1. 6A host only: boot Phase 5 preview on a separate boot medium; check CM5 platform, Mainsail/Moonraker, Kalico service and read-only RatOS Configurator. Record logs and USB enumeration with motor/heater activation inhibited.
2. Finish mechanical conversion, fit belt drives and check belt routing, tension, movement freedom and mechanical endstop/probe mounting. Reconcile actual wiring with the provisional config.
3. 6B offline compatibility: qualify Beacon and RatOS runtime extras against pinned Kalico, reconstruct includes and verify aliases, board firmware targets and thermal protections. Keep candidate config separate from active printer.cfg.
4. 6C physical electrical tests with safe isolation, confirm temperature readings, endstop state/polarity and motor mapping/directions before enabling any homing. Complete commissioning only when the mechanical assembly is ready.
5. 6D Beacon probe and Z/tilt commissioning; 6E heater/fan/PID and extrusion checks; 6F test print. Each stage requires a separate successful physical check; CI alone cannot satisfy them.

References: [Klipper configuration checks](https://www.klipper3d.org/Config_checks.html), [Beacon Contact](https://docs.beacon3d.com/contact/).

No new image build or live machine changes are included in this branch's initial audit.
