# Tested hardware and configuration

## Rat Rig V-Core 3.2H Hybrid 400

A single-tool V-Core 3.1 upgraded to the V-Core 3.2H Hybrid setup. Native
inverted hybrid CoreXY, four XY motors and three independent Z motors.
These observations belong to earlier private commissioning builds; they
are not hardware qualification of Phase 11. The catalogue contains other
printers, including Voron 2.4 350, which has not yet been physically
qualified with this project.

### Hardware

| Component | Owner's test hardware / configured selection |
| --- | --- |
| Host | Raspberry Pi Compute Module 5, 8 GB, ARM64 |
| Mainboard | BIGTREETECH Manta M8P V2.0, STM32H723 |
| Toolboard | LDO Orbitool O2s (T0), STM32F072, integrated accelerometer |
| Extruder | Orbiter 2.5, configured rotation distance 4.69 mm |
| Hotend | Phaetus Rapido 2 UHF, PT1000 with 2.2 kOhm pull-up |
| Probe | Beacon Rev H USB (firmware 2.1.0) |
| Filament sensor | Orbiter Smart Filament Sensor v2 |
| Display / camera | BTT HDMI7 / Logitech C910 |
| Interconnect | USB (no CAN); powered external hub and Orbitool adapter |
| Bed | AC mains heated bed, SSR, independent thermal cutoff reported by owner |
| Optional relay/UPS | BTT Relay V1.2 with alternative firmware; BTT UPS V1.0 (not qualified) |

### Motion configuration observed or selected

| Axes | Driver | Configured RMS run current | Microsteps | Rotation distance |
| --- | --- | --- | --- | --- |
| X, X1, Y, Y1 | TMC2209 | 1.1 A | 64 | 40 mm |
| Z, Z1, Z2 | TMC2209 | 1.1 A | 64 | 4 mm |
| Extruder | TMC2240 | 0.707 A | 64 | 4.69 mm |

The wizard selected LDO-42STH48-2504AC for the seven motion motors and
LDO-36STH20-1004AHG for the extruder. These model names and the currents
are configuration records, not independent nameplate or current measurements.
StealthChop was disabled in the reported configuration.

| Axis | Mainboard STEP | DIR GPIO | ENABLE GPIO | UART |
| --- | --- | --- | --- | --- |
| X | PE6 | PE5 | PC14 | PC13 |
| X1 | PG13 | PG12 | PG15 | PG14 |
| Y | PE2 | PE1 | PE4 | PE3 |
| Y1 | PB4 | PB3 | PB6 | PB5 |
| Z | PG9 | PD7 | PG11 | PG10 |
| Z1 | PD4 | PD3 | PD6 | PD5 |
| Z2 | PC7 | PC8 | PD2 | PC6 |

Pin numbers describe the reviewed board mapping, not a wiring instruction.
The specific machine has custom Y/Y1 polarity and a reduced Y travel limit.
Verify actual mechanism and pin polarity; do not copy private overrides.

### Probe, switches and thermal peripherals

| Component | Observed configuration |
| --- | --- |
| X physical switch | Orbitool PA2 |
| Y physical switch | Manta PF3 |
| Z virtual endstop | Beacon |
| Beacon X/Y offsets | 0 / 22.5 mm |
| Mesh | 7 x 7 points, bicubic; measured profile at 60 C |
| Hotend heater | 24 V, Orbitool PB9 |
| Hotend sensor | PT1000, Orbitool PA1 |
| Bed sensor | Generic 3950 |
| Hotend cooling | Sunon KDE1204PFV2 (owner identification), 50% maximum configured PWM, 10 kHz |
| Hotend fan tachometer | Orbitool PB12 |
| Part cooling | PWM with RPM feedback |
| Controller cooling | Mainboard fan, visually observed |

These are observed settings, not universal hardware defaults. In particular,
verify fan voltage and power stage before use. The private test machine's
legacy PD14 relay startup profile is not a public default recommendation.

### Commissioning evidence

| Test | Result before Phase 11 |
| --- | --- |
| Manta/Orbitool firmware identification and matching dictionaries | Observed |
| Automatic USB flash workflow | Observed on both boards |
| Native read-only MCU identification and clock synchronization | Passed |
| Cold full RatOS startup | Passed on the selected V-Core |
| Sensor readings, X/Y switch transitions | Observed |
| Hotend and bed PID calibration | Observed at 220 C / 80 C |
| Temperature regulation | Owner observed hotend +/-0.2 C; bed -0.05/+0.7 C |
| Fan response/tachometers | Observed; controller fan visually confirmed |
| XY homing and three-motor Z motion | Owner confirmed |
| Beacon Contact calibration and Proximity readings | Observed |
| Z-tilt | Observed final probed range 0.005475 mm, tolerance 0.020 mm |
| Bed mesh | Observed 49 clusters and saved profile at 60 C |
| Smart filament sensor | Input transitions observed; strict timed sequence did not pass |
| Input shaping / pressure advance | Qualification pending |
| Complete printing / extended reliability | Qualification pending |
| Voron 2.4 350 | Physical qualification pending |

A USB hub enumeration failure was encountered during some firmware restarts;
recovery was observed, but long-duration USB and restart stability still
need qualification. No result here establishes all electrical protections,
all board variants, long-duration printing or compatibility with every printer.
