# Phase 7C — Beacon and homing compatibility review (preview only)

Phase 7B booted on the owner's Raspberry Pi CM5: all four host services
were active, the core lifecycle and actual macro/dispatcher tests passed,
the offline NDJSON postprocessor protocol was validated, and no simulated
moves or operational printer configuration were produced.

Phase 7C retains the same MainsailOS, Kalico, Beacon, Configurator, Moonraker
and KlipperScreen pins. It qualifies additional RatOS runtime candidates
against the native Kalico and Beacon interfaces without activating them.

## Compatibility changes

- Guarded native Beacon contact/proximity selection using explicit registered
  probe identity. Preserve Beacon's native command multiplexing and the
  existing RatOS `PROBE_METHOD` syntax. Reject conflicting selections.
- Adapt RatOS Beacon mesh construction and profile saving to Kalico's
  native BedMesh, ZMesh and ProfileManager interfaces. Reject invalid,
  nonfinite or out-of-coverage compensation data.
- Adapt true-zero correction and user Z-offset helpers to explicit native
  probe selection; invalidate stale correction on relevant homing events.
- Adapt the RatOS homing override to native template dispatch. Remove the
  legacy fabricated Z position/homed-axis workaround: a configured positive
  Z hop with unknown Z is rejected. A safe physical first-Z-homing procedure
  remains to be qualified.
- Match the original upstream source hashes before patching. Link the
  four reviewed extras and one compatibility helper; all live load entry
  points remain blocked, as do the Phase 7B core loaders.
- Require isolated tests against actual pinned Kalico and Beacon Python
  interfaces with fake hardware, including native probe routing, mesh profile
  persistence, correction invalidation, homing refusal, and guarded offsets.
  Reparse the synthetic Phase 5 configurations with the patched templates.
  No physical motion, heating, MCU connection or print start is performed.

The static tests and an isolated partial pinned-source fixture were run in
development. The full ARM64 image build must run the complete pinned-source
and synthetic configuration checks. Import and fake lifecycle results do
not establish motion safety or electrical/mechanical compatibility.

Adaptive heat soak (unpinned pygam), resonance, operational RatOS macro
activation and print-path integration remain unqualified. The hardware
conversion is not complete. Do not copy a production printer.cfg into this
preview, flash any MCU, home, heat, calibrate or print with it.

## Local build (no GitHub Actions)

On the dedicated Ubuntu VM, from the Phase 7C branch checkout:

```bash
bash phase7c/validate.sh
bash phase7c/build-local.sh \
  ~/RatOS-Kalico-builds/phase6-20261221-161958/input.img.xz \
  ~/RatOS-Kalico-builds/phase7c-$(date +%Y%m%d-%H%M%S)
```

Use the original MainsailOS archive, not a previous customized image.
The build script verifies its checksum and uses a new directory, with
local Docker /dev binding and local logs. Retain the successful Phase
7B image and use separate boot media for testing.

## On-device review

Keep printer motion and heaters electrically isolated before booting.
Report the following over SSH:

```bash
cat /etc/ratos-kalico-build
systemctl is-active klipper moonraker ratos-configurator KlipperScreen
cat /var/lib/ratos-kalico-phase7c-review/beacon-homing-audit.json
```

Expected STAGE=phase7c-beacon-homing-review, HARDWARE_TESTED=no,
RATOS_CORE_LIVE_LOAD=blocked, RATOS_BEACON_LIVE_LOAD=blocked,
RATOS_HOMING_LIVE_LOAD=blocked, and no activated printer configuration.
Missing printer.cfg continues to be intentional.
