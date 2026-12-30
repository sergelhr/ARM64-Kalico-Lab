# Phase 7D — remaining runtime and Configurator preview

Phase 7C booted on the CM5 with Klipper (Kalico), Moonraker, RatOS
Configurator and HDMI KlipperScreen active. Both Configurator UI repairs
were tested on that device through the configuration review page. The
Manta M8P v2 and Orbitool O2s USB aliases were confirmed manually. The
V-Core conversion is still incomplete: do not activate the printer.

This build includes those two hash-gated UI patches before the initial
Next.js build, without changing the printer/system mutation allowlist.
The wizard stays review-only: firmware is not interrogated, compiled or
flashed, and no files are saved in the live printer config directory.

The exact observed board USB identities receive persistent udev aliases
under /dev/RatOS; other USB identities are not matched. Actual udev
properties and the aliases still need to be verified on boot. Beacon
continues to use its existing native USB serial link. Unconnected boards
remain unverified. No udev trigger is executed during the image build.

The remaining two RatOS extras are linked with live loaders blocked:

- Adaptive heat soak: pin pyGAM 0.10.1 and its two additional pure Python
  dependencies with SHA-256 hashes, preserve the existing NumPy/SciPy
  versions, check dependency consistency, fit the upstream model offline
  and test bounded worker and sample handling. The upstream training data
  comes from V-Core 4, not a validated model for this hybrid printer.
- Resonance generation: use the native Kalico sequence executor and
  four-segment, whole-cycle fixed-frequency sequence. Test invalid axes,
  unhomed rejection and restoration of native motion settings on fake
  moves and injected failure. Fixed-frequency waveform and physical
  behavior are not qualified on a printer.

All prior Phase 7 guards remain. A zero unresolved-prefix parser result
only shows that files exist and parse: it does not demonstrate live
loading, macro safety, board firmware compatibility or motion safety.
No actual hardware objects, heaters, motors or printer commands are used
by the new review. Preserve the existing RatOS macros but do not activate
them. Missing printer.cfg is intentional.

## Local build on the Ubuntu VM

From the Phase 7D branch:
```bash
bash phase7d/validate.sh
bash phase7d/build-local.sh \
  ~/RatOS-Kalico-builds/base/input.img.xz \
  ~/RatOS-Kalico-builds/phase7d-$(date +%Y%m%d-%H%M%S)
```

Use the original, unmodified MainsailOS 3.0.2 image archive. The build
requires 35 GiB free, checks the input checksum, runs local tests and
produces output.img and its SHA-256. No GitHub Actions minutes or
artifacts are used. Keep the known-good Phase 7C boot media and retain
the original base archive for future rebuilds.

The local static tests and an isolated resonance fixture were executed
during development. The real pyGAM model fit, complete pinned-source
lifecycle and reparse, and full ARM64 image build must run in the VM.

## On-device review

Keep motion and heater power isolated. Once booted, over SSH:
```bash
cat /etc/ratos-kalico-build
systemctl is-active klipper moonraker ratos-configurator KlipperScreen
ls -l /dev/RatOS/
cat /var/lib/ratos-kalico-phase7d-review/remaining-runtime-audit.json
```

The expected stage is phase7d-remaining-runtime-review. Both aliases
should point to the corresponding ttyACM devices. Verify the actual USB
properties if a link is absent:

```bash
for dev in /dev/serial/by-id/usb-Klipper*; do
  udevadm info --query=property --name="$dev" | grep -E '^ID_(BUS|SERIAL|USB_INTERFACE_NUM)='
done
```

Use the existing SSH tunnel for /configure/wizard. Check printer/board
selection, USB detection and review candidate files; do not activate
configuration or flash an MCU. Hardware commissioning and a real
RatOS macro print lifecycle remain future work.
