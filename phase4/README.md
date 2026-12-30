# Phase 4 — generated configuration review and offline postprocessor

Builds from the successful Phase 3 commit, retaining MainsailOS 3.0.2
ARM64, pinned Kalico, and the isolated read-only Configurator preview.
The web application may render actual configuration diffs, but can
**never save or activate** a printer configuration in this phase.

## Both target printers

CI exercises the pinned upstream generator and diff functions with
two synthetic profiles:

- Voron V2.4 350: upstream 300 mm test fixture resized to 350 mm.
  CoreXY, four Z motors and quad gantry leveling.
- V-Core 3.2H 400: upstream printer-definition defaults, USB-based
  board selections and a sample SuperPinda instead of Beacon.
  Native inverted hybrid CoreXY, dual X/Y rails and three-point Z tilt.

The boards, fans, probes, driver currents, heater settings, serial
identifiers and offsets are **test examples**, not verified user hardware.
Neither printer's config should be copied to an actual machine. No
firmware flashing or CAN setup is performed.

`configuration-audit.json` reports the full include tree resolved by
Kalico's actual configuration parser, correct kinematics, motor and
leveling sections, heater limits, no CAN or Beacon, and unresolved
non-native section prefixes. Parsing does not instantiate firmware extras,
peripherals, or imply operational compatibility. The generated source
is stored as JSON rather than as an installable printer configuration.

## Candidate compatibility changes

- Correct `named_offsets.py` motor-off handler for the pinned Kalico
  event that carries no print-time argument. Mock lifecycle, transform
  arithmetic, and no-motion reset checks exercise it and fastconfig.
- Disable force-move and unknown-generator acceptance in the candidate
  base configuration. Existing macros requiring force-move still need
  redesign/review before any live use.
- Run the actual upstream G-code inspector with a pinned non-IDEX
  PrusaSlicer example and reject an unrecognized input.
- Build a restricted offline CLI entry point using upstream esbuild.
  Check the NDJSON success payload consumed by RatOS and verify the
  G-code file hash is unchanged. The wrapper only accepts
  `postprocess --non-interactive <copy.gcode>` with an explicit staging
  workspace/environment file. It rejects overwrite flags and paths
  outside the staging folder.
- Do not install the `ratos` command, link any Klippy extras or activate
  the Python print hook. Full transform/print integration, Beacon,
  safe homing API redesign, extension runtime qualification and physical
  checks are still blocked.
- Retain the Phase 1 firmware pin and Phase 2 denylist-by-default
  Configurator. The upstream RatOS migration, setup, doctor, firmware
  flashing and update manager scripts remain prohibited.

## Validation and artifacts

`bash phase4/validate.sh` runs inherited and new local unit tests.
`bash phase4/validate.sh --upstream` clones pinned sources, installs
pinned pnpm dependencies, validates the real generator for both targets,
uses Kalico's parser, tests mock extras, builds and tests the offline CLI.
Node 20.19.2 and pnpm 9.14.2 match the Phase 2 build. The CI job publishes
the synthetic review artifact separately from the image.

The ARM64 image repeats those checks against the native ARM64 toolchain,
then starts the built web app on loopback and checks the actual HTTP
`printer.getFilesToWrite` diff endpoint for both profiles and that
`printer.saveConfiguration` / `printer.flashBeacon` remain forbidden.

Review results are under `/var/lib/ratos-kalico-phase4-review/` on the
image (not the live config directory). The image stays host-only with no
active `printer.cfg`. Access the Configurator over the SSH tunnel
described in the Phase 2 guide. The user must verify hardware before a
subsequent controlled commissioning phase can enable actual printer
control.
