# Phase 7G — Native read-only MCU protocol review

Incremental update for a booted Phase 7D + 7E repair (or full 7E image).
No image build, automatic firmware action, or GitHub Actions required.

## Phase 7F evidence (reported by Serge, 2026-12-22)

Both observed boards were manually flashed with the reviewed Phase 7E
candidates using DFU, then identified on the CM5. The Manta application used
0x08020000 and the Orbitool used 0x08000000. Both reported Kalico
v2026.12.00-1-gd13618c6, pinned host commit
d13618c659f49b1a9235c80a5b16fc4cc6967952, matching expected chip and RatOS
alias, and exact candidate dictionary SHA256:

| Board | MCU | Dictionary SHA256 |
| --- | --- | --- |
| Manta M8P V2.0 | stm32h723xx | 86d8decabf66011051b9c343ca9db5ff88c765b9012556536789fc3a8113aeb6 |
| Orbitool O2s T0 | stm32f072xb | 9d9e3f93f453357d379e06b8d6b825864b87dc1f980e23896c12f82b509e3f44 |

These are user-supplied physical identification results, not full protocol
or electrical commissioning evidence. Beacon firmware was not changed.
The build candidates' hashes are intentionally fixed to these specific
observed dictionaries; a different build is rejected for review.

## Scope of Phase 7G

Reuse Kalico's pinned native SerialReader and ClockSync directly, not the
Printer object or a temporary printer.cfg. The only wire exchanges are
identify, get_config, get_uptime and get_clock. Each MCU uses its own
ClockSync serial session, exclusively and sequentially. Cross-MCU
scheduling is not tested. No configure/finalize, reboot, reset, AVR
programmer-leave, flash, pins, heaters, motors or probe commands. The
read-only MCU configuration query must report unconfigured and not shut
down before and after the clock test. Progress must occur in at least
4 of 5 observation windows, and measured clock frequency must be within
1% of its declared frequency. USB identity, alias and firmware dictionary
must match, with no observed firmware shutdown or startup event.
Opening a port can still affect hardware; this is a physically isolated
bench test only. Do not use it on an operational printer.

The Beacon test only reads the known USB identity and sysfs metadata;
it never opens its serial port and does not qualify its firmware,
calibration or probing protocol. Absence of Beacon is reported separately
and makes the combined shell check return nonzero.

The Configurator's existing firmwareReview API is extended to display
historical native read-only bench results. The legacy reset/flashing
routes stay denied and the UI has no device access. Full protocol_compatible
remains null; the narrower bench_protocol_compatible means only the above
queries and clock test passed, not full MCU compatibility. Every run
invalidates older Phase 7E/7G board reports before checking, and uses the
same exclusive review lock. Legacy 7E identification can replace those
reports and does not claim a Phase 7G pass. The aggregate audit therefore
represents a historical run, not continuing device health.

## Install on the CM5

Use the existing private checkout and branch, as pi. No automatic MCU
actions are performed. The repair needs 3 GiB free for the existing
Next.js build and a retained backup; Node 22 and package dependencies
remain unchanged.

```bash
bash phase7g/validate.sh
bash phase7g/repair.sh
```

The installer checks existing manifest guards, exact pinned firmware
and Configurator HEADs, the previous report-reader source, and the
Configurator sandbox. It backs up and rebuilds the two UI source files,
checks HTTP guard responses, and installs the diagnostic files root-owned.
If the build or smoke checks fail it attempts rollback. The original
image stage and runtime blocks are retained. The manifest's installed
status does not certify target tests.

## Physical bench test

Keep motors and heaters electrically isolated and ensure stable board power
with normal watchdog/relay protection. If the watchdog prevents a safe
bench test, use an appropriate isolated low-voltage bench supply rather than
defeating the installed safety protections. Do not connect or disconnect
non-USB wiring with power applied. Reconnect Beacon USB for enumeration.
On the CM5, ensure no printer.cfg or operational configuration; stop the
preview Klipper service explicitly and run:

```bash
sudo systemctl stop klipper
sudo ratos-kalico-protocol-review --bench-isolated
cat /var/lib/ratos-kalico-phase7g-review/protocol-audit.json
sudo systemctl start klipper
systemctl is-active klipper moonraker ratos-configurator KlipperScreen
```

The checker never changes service state. If any check fails, keep the
machine isolated, collect the report and do not reset or flash automatically.
Check the wizard using the existing SSH tunnel and Refresh firmware report.

Expected fields after a successful physical bench run:

- both_read_only_protocols_passed: true
- beacon_usb_identified: true (USB identification only)
- full_mcu_protocol_tested: false
- cross_mcu_scheduling_tested: false
- hardware_tested: false (no electrical/mechanical commissioning)
- printer_config_activated: false
- operational: false

All full printer configuration and runtime activation remains blocked.
No physical MCU protocol or target UI build was exercised during development.
The local unit tests include simulated protocol input, fault rejection,
and source/guard checks. The optional KALICO_CLOCKSYNC_SOURCE environment
variable points at the exact pinned klippy/clocksync.py for an additional
native implementation test with a fake transport; it was exercised during
development against the source retrieved at the pinned commit.
