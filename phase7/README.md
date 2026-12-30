# Phase 7A — RatOS runtime qualification (local builds only)

Phase 6B booted on the owner's CM5, Mainsail showed Kalico, Beacon and
KlipperScreen, and HDMI was confirmed. This is host validation, not a
commissioned printer. Keep the known-good Phase 6B medium intact.

Phase 7A introduces a fail-closed runtime audit during the image build.
The nine missing RatOS extras are taken from the **existing pinned**
Configurator checkout, with the inherited Phase 3/4 compatibility patches.
The RatOS macro/configuration tree is preserved. No new firmware version,
Moonraker version, Beacon version, UI or hardware profile is substituted.

| Extension | Phase 7A policy |
|---|---|
| fastconfig | Canonical import and mock snapshot lifecycle required; only this extra is linked for future use |
| named_offsets | Canonical import probe and patched motor-off mock lifecycle; not linked (depends on RatOS) |
| ratos | Isolated import probe; runtime, macros and postprocessor still unqualified |
| ratos_homing | Isolated import probe only; homing safety/API port pending |
| resonance_generator | Isolated import probe only; motion qualification pending |
| beacon_mesh | Isolated import probe only; mesh/probe APIs pending |
| beacon_adaptive_heat_soak | Source inventory only; unpinned pygam and thermal lifecycle pending |
| beacon_true_zero_correction | Isolated import probe only; contact/Z safety pending |
| beacon_user_z_offset | Isolated import probe only; offsets and persistence pending |

The Phase 6B Beacon canonical import correction is included: the Kalico
repository root is on PYTHONPATH and its compatibility hook is installed.
This avoids importing the same source through incompatible package names.

The isolated import probes report success, failure or timeout independently;
a failed optional candidate **does not** become a qualified extension. The
fastconfig import, inherited mock lifecycle, source inventory and guards are
mandatory. These tests do not instantiate a printer object, invoke G-code,
open an MCU, heat a heater or move a motor. All other RatOS extras remain
unlinked after the import subprocesses terminate. Legacy RatOS kinematics
and native Kalico files must not be overwritten.

## Build on the Ubuntu Hyper-V VM (no Actions)

From a clean checkout of this branch:

```bash
bash phase7/validate.sh
```

The test script runs the local static checks and assembles the inherited overlay.
For a fresh build, use the original MainsailOS 3.0.2 input (not Phase 6 output).
The local helper verifies the official compressed SHA-256 if given the .img.xz.
If you only kept the decompressed original .img, use the explicit raw option;
a raw image is not independently authenticated. Choose a new empty workspace.

```bash
bash phase7/build-local.sh /absolute/path/to/input.img.xz "$HOME/build-phase7"
# Alternative, only with the known ORIGINAL decompressed MainsailOS input:
# bash phase7/build-local.sh --raw /absolute/path/to/input.img "$HOME/build-phase7"
```

The helper deliberately uses the same privileged CustoPiZer container and
/dev bind mount that resolved the loop-device issue on the dedicated VM.
The container tag remains mutable, so the build is not fully reproducible.
No Actions jobs or GitHub image artifacts are used. Build logs and output
remain on the VM. Do not mount additional host disks into the container.
Copy output.img and its checksum to Windows only after the build succeeds.

## On-device review

Use separate boot media and keep motors and heaters electrically isolated.
The expected manifest label is STAGE=phase7a-runtime-review; still
HARDWARE_TESTED=no, CONFIGURATOR_STATUS=preview-only,
RATOS_MACROS=preserved-not-activated.

```bash
cat /etc/ratos-kalico-build
systemctl is-active klipper moonraker ratos-configurator KlipperScreen
cat /var/lib/ratos-kalico-phase7-review/runtime-audit.json
ls -l ~/klipper/klippy/extras/{beacon,fastconfig}.py
test ! -e ~/printer_data/config/printer.cfg && echo "Preview: no live config"
```

The missing printer.cfg halt remains intentional in this image. Do not
copy generated JSON or old printer.cfg into the live config directory.
A passing import is not proof of working macros or safe printer operation.
Keep RatOS Configurator's preview write protections and the native Kalico
hybrid inversion guard. Next, port the core RatOS lifecycle and named-offset
integration together, then address homing and Beacon mesh/contact functions.
Physical commissioning is a separate gate for each printer.
