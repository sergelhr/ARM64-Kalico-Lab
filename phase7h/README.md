# Phase 7H — Actual candidate configuration and legacy fan review

This phase builds on the verified physical Phase 7G result reported on
2026-12-22: both MCUs passed the native read-only identify/get_config/
clocksync bench test; Manta clock error 0.00054%, Orbitool 0.00117%,
both 5/5 progress windows; Beacon Rev H USB enumerated. No full MCU
protocol, pin I/O, motion, probing or printer configuration was activated.

## Purpose

Add a single bounded export endpoint to the existing isolated Configurator
and a Download review JSON button on the final wizard page. The endpoint
uses the actual pinned generator and the current wizard selections for
the V-Core 3.2H 400, Manta M8P v2 and one Orbitool O2s. It returns serialized
settings and generated file contents (not diskContent, logs, or unrelated
files); it does not call saveConfiguration, savePrinterSettings, flashing,
or service actions. It rejects other board/printer layouts and unexpected
file names. The existing Voron preview is unchanged; export support for
Voron is outside this increment. Output is JSON and no live printer.cfg
is created. All existing runtime loading blocks, firmware mutation blocks
and Configurator sandbox settings remain intact.

The audit temporarily materializes only the fixed generated file inventory
under a fresh temporary directory, alongside a link to the current
Configurator's pinned templates. It uses Kalico's own parser with restricted
includes. No Printer, MCU, heater, macro, motor, probe or script object is
loaded. The result reports the include/file hashes, expected mapping
comparisons, physical pin collisions among the reviewed signals, motor
currents and direction settings, temperature defaults, actual USB path
resolution (no serial device opened), legacy fan comparison and runtime
sections. Comparisons are against the Phase 5 candidate reference, not
electrical validation. Unmatched reference values are expected to require
owner review. An audit exit code of zero means the report was generated,
NOT that mismatches are absent or printing is authorized.

## Prior custom fan configuration

The owner's earlier RatRig-VCore32H-backup.zip contains custom [fan] and
[heater_fan toolhead_cooling_fan] sections in config/printer.cfg. Preserve
them in [fan-reference.json](fan-reference.json) as a separate review
reference, with the old alias resolution and polarity. The generator
output is never automatically modified with the prior overrides.

- Part cooling: O2s PB0 PWM, PB14 enable, PA14 tachometer with pull-up,
  2 pulses/revolution, 0.0005 s poll, 0.00004 s cycle (25 kHz),
  software PWM and shutdown speed 0.
- Hotend cooling: inverted O2s PB15, PB12 tachometer with pull-up,
  2 pulses/revolution, 0.0005 s poll. The old generated section also had
  heater extruder and shutdown speed 1.
- Controller cooling: Manta PF6 in the old generated config.

These reflect the supplied prior configuration, not verified wiring or
fan supply voltages. Confirm fan types, supply and tachometer wiring
before activation. The prior backup also contained a custom printer
power relay and shutdown macros; these are deliberately **not imported**.
Review the watchdog and safe power-control lifecycle separately.

## Install on the existing CM5

Run while the original printer configuration is inactive, with Phase 7G
already installed and its root-owned aggregate audit passed. Requires
3 GiB free for the Next build and backup, not a new disk image. The
installer hashes the actual source files, applies the incremental patch,
rebuilds using the existing Node 22/pnpm lock, attempts rollback on
failure, and smoke-tests the export endpoint with the Phase 5 synthetic
fixture. The fixture is not saved or used as the user's selections.
Legacy save/flash endpoints remain denied. No GitHub Actions required.

```bash
bash phase7h/validate.sh
bash phase7h/repair.sh
```

Open the existing SSH-tunneled Configurator wizard. Select the actual
printer, Manta, Orbitool, Orbiter 2.5 (review), Rapido 2 UHF PT1000 (review),
Beacon, physical X endstop on toolboard, and smart filament sensor.
Select fans based on the actual connections (the separate audit retains
the special previous overrides). On Review configuration click
**Download review JSON**. Transfer that browser download to the CM5 home
directory with SCP/FileZilla. Do not copy it or any generated config to
printer_data/config.

On the CM5 from the Phase 7H checkout:

```bash
set -o pipefail
/home/pi/klippy-env/bin/python phase7h/audit_candidate.py \
  ~/ratos-kalico-phase7h-review.json | tee ~/phase7h-audit.json
```

Provide the download and audit report for review. The audit never creates
an active config or authorizes activation. If Beacon's default /dev/beacon
alias does not resolve to the observed by-id device, the audit reports
that mismatch and the exact verified USB path for later review.

## Incremental repair for the original Phase 7H installation

The actual wizard sends the printer size as an XYZ object, rather than
the numeric size in the synthetic fixture. The corrected export and
offline audit accept the exact 400 mm cube as an object, number, or
string ID. The review page reads the existing Phase 7G reports and labels
passing results **Bench passed (last check)**. It does not expose live USB
devices or claim the printer has passed electrical commissioning.

For an already installed original Phase 7H, update the checkout and use
the incremental repair (not repair.sh again):

```bash
bash phase7h/validate.sh
bash phase7h/repair-size.sh
```

Fresh Phase 7H installations use repair.sh and include both fixes.
Rebuilds only the Configurator, with backup and rollback. Reload the
browser (Ctrl+F5), complete Review configuration, click Download review
JSON, and look for `ratos-kalico-phase7h-review.json` in the browser's
Downloads (Ctrl+J). No JSON is written to the CM5 by the export itself.
The target-side smoke check now covers all three size encodings, rejects
a non-400 cubic profile, and retains the blocked save and flash checks.

## Download progress hotfix

The upstream tRPC useMutation success override waits for all cached
queries to refresh. Exporting a read-only JSON bundle does not require
that refresh. The updated button uses a direct, same-origin POST to the
existing export endpoint, with a 30-second browser timeout, visible error
status, and a guaranteed reset of the loading state. No server permissions,
configuration, firmware or device access changed.

If the size/board-badge hotfix is already installed (the manifest contains
PHASE7H_SIZE_FORMAT and PHASE7H_BOARD_BADGES), update your checkout and run:

```bash
bash phase7h/validate.sh
bash phase7h/repair-download.sh
```

The installer rebuilds only the Configurator and checks the existing
endpoint using synthetic data. Fresh installs and original Phase 7H
repairs already include this fix. The final user export still requires
browser validation.

## Development validation

Inherited and 9 new local tests passed, including the actual pinned Kalico
configuration parser with a simulated include fixture (optional
KALICO_PARSER_SOURCE points to the pinned source checkout). The source
patch was composed against the exact upstream router and reproduced
Phase 7G wizard/middleware files. Actual target TypeScript/Next build,
HTTP export, user selections and complete include tree remain to be tested
on the CM5. This phase intentionally does not activate RatOS extensions,
watchdog/power macros or printer.cfg. The incomplete V-Core conversion
requires wiring, fan/thermal protection and mechanical checks first.
