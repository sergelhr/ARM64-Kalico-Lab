# Phase 5 — hardware-specific Rat Rig review

Phase 4 image build #5 succeeded. Phase 5 retains the MainsailOS 3.0.2
ARM64 base, Kalico and read-only RatOS Configurator. The new
[serialized review profile](overlay/files/phase5-profile.json) is based
on the owner's confirmed hardware, not a commissioned printer.cfg.

| Confirmed | Hardware |
|---|---|
| Printer | V-Core 3.2H 400, single tool, inverted hybrid CoreXY |
| Host | Raspberry Pi Compute Module 5 |
| Mainboard | BIGTREETECH Manta M8P v2.0 |
| Motion | Four XY and three Z motors, TMC2209 |
| Toolboard | Orbitool O2S USB, TMC2240, ADXL345 |
| Extruder | Orbiter v2.5 |
| Hotend | Rapido 2 UHF, PT1000 |
| Probe | Beacon H (USB) |
| Filament sensor | Orbiter Smart Filament Sensor v2 |
| X homing | Physical X stop on the toolboard, V-Core 4-style |
| CAN | Not used |

The review uses the existing 3.2H 400 geometry, not V-Core 4 kinematics.
The upstream Manta V2 pin table is the reference for the candidate
motor slots: X=1, Y=2, Y1=4, X1=5, Z=6, Z1=7, Z2=8; slot 3 is unused.
This is **not** a confirmation of the user's wiring. The O2S X stop is
PA2; Y stop is the candidate Manta PF3. Verify electrical polarity and
physical homing directions. The board and sensor identities are confirmed;
serial IDs, stepper models/current/voltage, slot assignments, fan types
and fan supply voltage, bed sensor, nozzle, PID, rotation distances,
Beacon offsets and model are not. All these are inherited examples or
review assumptions. Calibration and safe operating limits are required.

## Changes

- Reuse the pinned O2S, Manta M8P v2.0, Beacon and smart-sensor
  definitions. Add selectable **review** hardware choices for Orbiter
  2.5 (manufacturer nominal rotation distance 4.69) and Rapido 2 UHF
  PT1000 (derived from the existing Rapido Plus UHF template; heater and
  temperature limits are not validated for this exact assembly).
- Emit required 12 kOhm TMC2240 rref for the O2S only; retain mapped UART,
  O2S PT1000 2.2 kOhm pull-up and manufacturer heater protection settings.
- Verify actual native Kalico parser output, motors/pins, dual-driver
  counts, Beacon Z virtual endstop, filament switch/button, ADXL345 and
  no CAN. Beacon is included in generated review config but its plugin is
  **not installed or runtime qualified** by this phase.
- Phase 5 overlay assembly applies the scoped generator change before
  compiling the Configurator; earlier phase files stay unchanged.
  The ARM image tests the real read-only HTTP diff endpoint and rejects
  save/flash. Voron remains covered by the inherited Phase 4 synthetic
  regression. It is not changed to this hardware profile.

## Validation

Run `bash phase5/validate.sh` (local structural/unit tests) or
`bash phase5/validate.sh --upstream` (pinned source generation, inherited
regressions, Kalico parser). GitHub Actions emits
`RatOS-Kalico-phase5-review`, then optionally builds the ARM64 image.
The image includes a JSON review under
`/var/lib/ratos-kalico-phase5-review/`, separate from active printer files.
No save, live printer.cfg, firmware flash, heater or motor activation.
Use the same SSH tunnel as Phase 2 to inspect the Configurator.

Before commissioning: provide the current working Rat Rig config backup
including user overrides and board serial paths, verify stepper slots
and currents, fan/bed wiring, Beacon H offsets and mounting, CM5 boot
medium and USB enumeration; qualify Beacon and remaining RatOS runtime
extensions on Kalico. No automatic migration or physical control.

## Hardware references

- [Pinned RatOS Configurator](https://github.com/Rat-OS/RatOS-configurator/tree/9a820c035a4f112a5c78087ab343b5523be62831/configuration)
- [Orbiter v2.5](https://www.orbiterprojects.com/orbiter-v2-5/)
- [Orbiter v2.0/O2S TMC2240 reference](https://www.orbiterprojects.com/orbiter-v2-0/)
- [Orbitool boards](https://www.orbiterprojects.com/orbitools/)
- [Phaetus Rapido 2 Plus PT1000](https://www.phaetus.com/products/rapido-plus-hotend-2)
- [Beacon contact documentation](https://docs.beacon3d.com/contact/)
