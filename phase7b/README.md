# Phase 7B — Core RatOS runtime qualification (preview only)

Phase 7A was built and booted on the owner's CM5. The supplied manifest
identified Phase 7A; Kalico, Moonraker, RatOS Configurator and KlipperScreen
were all active. Eight extension imports passed, and the ninth (adaptive
heat soak) was intentionally not attempted because pygam is unpinned.
The Phase 7A mock fastconfig and named-offset tests also passed.

Phase 7B builds on that result without changing firmware, Configurator,
Beacon, Moonraker or KlipperScreen source pins. It applies the core patches
only when the RatOS and named-offset source hashes match the CM5 audit.
The original RatOS source and license notices are preserved.

## Changes and checks

- Core RatOS lifecycle: validate virtual SD dependency, allow status queries
  before the printable-area macro initializes without inventing a position,
  prevent continuing with uninitialized geometry, and respect Kalico's
  G-code mutex when echoing debug messages from event handlers.
- Correct virtual SD case-insensitive lookup; reject ambiguous filenames,
  path traversal and files escaping the SD root through symlinks.
- Named offsets: resolve dependencies before command overrides, validate saved
  state before native restoration, and reject moving restore until its motion
  sequencing is qualified.
- Link the two patched extras beside already-linked fastconfig and Beacon.
  Both core `load_config` entry points explicitly reject live configuration.
  Only the isolated test creates their software objects.
- Run the real pinned Kalico GCodeDispatch, GCodeMove and Jinja macro renderer
  with a fake printer, fake mutex and a fake toolhead. Verify nested debug
  dispatch, offset arithmetic, native save and no-move restore, motor-off
  without G-code lock, macro status bridge, actual DEBUG_ECHO and RATOS_ECHO
  template rendering, and zero requested simulated toolhead motion.
- Verify the real Phase 4 read-only postprocessor's NDJSON protocol; reject
  unsupported or transformed input, warning/error/duplicate terminal records
  and nonfinite first-move coordinates. The inspection CLI is not connected
  to print start, installed as `ratos`, or allowed to alter print files.

There is no full user macro execution, live Moonraker print-path validation,
or hardware qualification here. The full operational runtime, moving
restore, homing, resonance, Beacon mesh/contact/heat soak, print-start
postprocessor, and Configurator write operations remain blocked. The
printer must not be used to print from this preview. A native module import
or mocked lifecycle does not establish hardware safety.

## Build locally (no GitHub Actions)

Run from the new branch checkout on the dedicated Ubuntu VM:

```bash
bash phase7b/validate.sh
bash phase7b/build-local.sh \
  ~/RatOS-Kalico-builds/phase6-20261221-161958/input.img.xz \
  ~/RatOS-Kalico-builds/phase7b-$(date +%Y%m%d-%H%M%S)
```

The example input path is the original official MainsailOS archive the owner
used for Phase 7A. The script verifies its checksum and creates a new build
directory. It uses the previously working Docker /dev bind mount and logs
locally, never GitHub Actions. Retain the successful Phase 7A recovery image.

## On-device review

Boot on separate media with printer motion and heaters electrically isolated,
then report the following over SSH:

```bash
cat /etc/ratos-kalico-build
systemctl is-active klipper moonraker ratos-configurator KlipperScreen
cat /var/lib/ratos-kalico-phase7b-review/core-runtime-audit.json
```

Expected STAGE=phase7b-core-runtime-review, HARDWARE_TESTED=no,
RATOS_CORE_LIVE_LOAD=blocked and the audit reports zero simulated moves.
Missing printer.cfg continues to be intentional.
