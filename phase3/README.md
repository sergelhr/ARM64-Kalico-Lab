# Phase 3 — Kalico compatibility preview

Builds directly on the successful Phase 2 image. Version pins, MainsailOS
3.0.2 (Trixie/ARM64), Kalico's existing service and directory layout,
and the restricted web Configurator are unchanged. This is **not a
print-ready image**. No printer config is installed, no MCU is flashed,
no new Klippy extras are linked, and no upstream RatOS install,
migration, doctor, or update scripts are executed.

## Targeted ports

| Target | Phase 3 change | Validation |
| --- | --- | --- |
| Voron V2.4 350 | Keep native CoreXY and the original profile | Existing definition and base-kinematics checks |
| Rat Rig V-Core 3.2H 400 | Replace obsolete `ratos_hybrid_corexy` with Kalico native `hybrid_corexy` and `invert_kinematics: true` | Actual pinned native kinematics executed with mock rails: dual-X modes, Y endstop association, position transform, homing transitions, range checks and Z speed limits |
| VERIFY_HYBRID_INVERTED | Require native hybrid kinematics AND inversion; invalid/missing/legacy states emergency-stop | Jinja render tests with mock settings, no physical motion |
| ratos.py | Adapt three-argument ZMesh constructor to Kalico's two-argument API | Numerical mesh copy and zero-reference checks using pinned upstream class |
| resonance_generator.py | Import ToolHead from klippy.toolhead | Python syntax only; not a runtime qualification |

The patch is applied to the pinned Configurator source, before image delivery.
It does not change standard acceleration, bed temperature limits or part
cooling settings. It validates every exact upstream anchor before any
write. No changes to the Kalico checkout are expected.

## Remaining compatibility gates

- `fastconfig.py` / `named_offsets.py`: candidate extras, not installed.
  Exercise actual host lifecycle and status/move-transform APIs in simulation
  before enabling.
- `ratos.py`: mesh constructor only; other hooks and its external
  `ratos postprocess --non-interactive` dependency are not qualified.
  CLI installation and print postprocessing are still blocked.
- `resonance_generator.py`: import fixed; test executor behavior, error
  cleanup and motion safety not yet qualified. Never run on real hardware
  at this stage.
- `ratos_homing.py`: old numeric `homing_axes` argument and temporary
  false-Z-homed behavior require a safe redesign; no bypass of homing
  interlocks.
- `beacon_mesh.py`: old mesh constructor and probe API assumptions.
  No Beacon activation or emulation. No CAN assumptions added.
- The upstream `gcode_shell_command` must not replace Kalico's native
  implementation. Shell actions stay disabled.
- The legacy RatOS Klipper migration and update manager would reset the
  project to an incompatible RatOS fork: prohibited. No automatic
  firmware updates or flashing.
- Review `force_move` and unknown-G-code-generator settings before
  operational config generation; they are present in upstream template
  data, not enabled in the host-only preview.
- Other printers/IDEX variants are out of scope. The native inversion
  guard intentionally rejects legacy hybrid configurations.
- Runtime macro semantics, actual per-printer generated config files,
  independent board pinouts, heater/probe protection, endstop directions,
  homing, motion and real printing remain unverified.

## Validation

`bash phase3/validate.sh` runs inherited checks and patch unit tests.
`bash phase3/validate.sh --upstream` clones the exact pinned source
commits, applies the compatibility patch, and checks native hybrid
transforms/limits, mesh math, the fail-closed inversion guard, and Jinja
syntax across the shared and target-printer macro files. Jinja and Python
unit tests do not establish printer runtime compatibility.

The image stage repeats the same source tests in Kalico's own virtualenv,
writes `/etc/ratos-kalico-compatibility.json`, and repeats the Phase 2
wizard/API/denylist smoke checks. The version manifest remains available
at `/etc/ratos-kalico-build`. Configurator access remains via localhost
and SSH tunneling as documented in [Phase 2](../phase2/README.md).

## Image build

Branch `kalico/phase-3` runs validation only; the explicitly approved
`kalico/build-phase-3` branch runs validation and an ARM64 image build.
The image and SHA-256 files are attached to a private GitHub Actions run,
with five-day artifact retention.

Before using either printer, follow a separate hardware-specific
qualification phase with backed-up original settings and safe manual
validation. Never use this image for heating, homing, motion, or printing.
