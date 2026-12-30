# Consolidated ARM64 commissioning image — Phase 11 private preview

See [Phase 11 private development guide](phase11/README.md) for the current build commands, version status and publication checklist. Historical Phase 10D instructions remain below for reference.

See [Phase 10D homing correction and rollback](full/PHASE10D.md). Configured Klipper is enabled at boot; no automatic homing.

See [Phase 10 native hybrid XY](phase10/README.md) for the new final overlay,
firmware catalogue, integrated first Save & Apply, Manta PD14, LAN setup and commissioning.
The full native XY configuration remains an operator-qualified selection,
not an automatically activated printer. The original Z-only profile below
remains available as an alternative, not the normal four-XY configuration.

This replaces the small incremental Phase 8 bench releases. Phase 8B cold sensor
readings, Phase 8C switch transitions and Phase 8C2 fan tests were observed on the
owner's machine; smart filament signals were observed but the strict 8C3
sequence failed. Phase 8D1 was an offline review, not a physical driver test.
No hardware audit is transplanted into a fresh image.

Phase 9C update: the full RatOS qualification/Apply source is now packaged
in `/usr/local/share/ratos-kalico-release`. It fixes the early Moonraker query
to fastconfig and separates personal/calibration parameters from generated
RatOS.cfg. The image build runs offline tests against the pinned native parser
and SAVE_CONFIG, with no MCU I/O. See `release/full/README.md` for the fresh
qualification requirement. Existing live heaters, motors, calibration files
and qualified runtime are not changed by building a new image.

## Build on the Ubuntu VM, no GitHub Actions

The image is rebuilt from the original verified MainsailOS 3.0.2 ARM64 archive.
At least 35 GiB of free space is required (50 GiB recommended). The release pins
remain Kalico d13618c659f49b1a9235c80a5b16fc4cc6967952 and RatOS Configurator
source/v2.1.3 (9a820c035a4f112a5c78087ab343b5523be62831), the latest checked
upstream revisions at preparation. The user's existing MCU images reported
this Kalico revision and matching dictionaries in Phase 7G; no automatic flash.

    cd ~/RatOS-Kalico-phase7h
    git fetch origin kalico/phase-10d
    git worktree add --detach ~/RatOS-Kalico-phase10d FETCH_HEAD
    cd ~/RatOS-Kalico-phase10d
    bash release/build-local.sh --printer vcore ~/RatOS-Kalico-builds/base/input.img.xz ~/RatOS-Kalico-builds/phase10d-$(date +%Y%m%d-%H%M%S)

Choose the image identity with `--printer vcore` (default) or `--printer voron`:
 
| Profile | Display name | mDNS name |
| --- | --- | --- |
| vcore | V-Core 3.2H 400 | ratos-kalico.local |
| voron | Voron 2.4 350 | ratos-voron.local |

The image installs the pinned RatOS sidebar logo and favicon, initial Mainsail
printer name, the original HELLO_RATOS welcome PNG at its expected Moonraker
URL, a descriptive RatOS base-image label, and enables Avahi. No existing
Mainsail dashboard or presets are imported. The Phase 11 LAN installer serves the Configurator directly through the
existing HTTP Mainsail site, without a login, TLS certificate or port 8443.
It accepts the selected private subnet and exact local hosts/origins. On a
fresh image the first-boot service provisions the route. Use a trusted LAN;
all available operations are accessible to devices on that LAN.
The Voron
identity does not qualify its hardware or change Save & Apply eligibility.

Use a fresh output directory and keep the original compressed base archive.
After the actual build succeeds, transfer output.img and output.img.sha256
from the printed output directory. Verify the checksum before imaging.

## Optional incremental controls

For the existing booted consolidated image, see [Enable persistent candidate saving and explicit armed DFU firmware controls](controls/README.md). These controls are installed separately; a full image rebuild is not needed.

## Contents and boundaries

MainsailOS 3.0.2, Kalico, Moonraker, full RatOS Configurator source and wizard
(with existing preview isolation), candidate config export and persistent save for the full native RatOS printer catalogue, RatOS macros and guarded runtime candidates, Beacon
host extension and HDMI KlipperScreen, Sonar, Crowsnest and exact RatRig USB aliases.
The build smoke-tests multiple printer families (including dual-tool IDEX) and denied system/mutation routes. Only the V-Core 3.2H has been hardware tested; the current live activation qualifier remains specific to its reviewed hardware.
Phase 10 includes the persistent candidate Save and catalogue firmware menu.
Actual hardware flash requires the existing scoped operator workflow.
Live Save & Apply is preinstalled and runs cold qualification of the actual selection on explicit click;
printing and automatic activation are not enabled. The full
printer files downloaded by the wizard are review files only. The previous
custom fan options remain available as legacy-fan-reference.json in
/usr/local/share/ratos-kalico-commissioning; the dedicated cold Z profile does
not activate fan outputs. Ensure adequate controller cooling independently
while testing. Relay and UPS outputs are absent from this profile. Upstream
configuration catalog may contain inactive example definitions.

## RatRig commissioning mode

The image contains a fixed, installable Z-only profile using the reviewed
Manta M8P v2 pin map, three TMC2209 drivers, 64 microsteps, 4 mm rotation
distance, 1.1 A RMS candidate current, and both cold temperature sensors.
Driver UART configuration is performed by Kalico when the service starts;
the currents, wiring and actual motion must still be physically confirmed.
There is no XY/E/heater, Beacon, homing, Z tilt, printing or relay/UPS control
in the live profile. The three motors use a single native motion queue.
No automatic move. Installation refuses to overwrite an existing
printer.cfg. This is intentionally not Voron-compatible.

Before starting, verify all three Z motor slots, direction/wiring and screw
lead, driver current suitability, clear bed travel, independent emergency
power-off and heater isolation; confirm cooling. In particular, the previously
flashed Manta firmware reports INITIAL_PINS=PD14: omission of the relay output
from host config cannot remove that MCU startup behavior. The relay-control
signal must be disconnected from PD14 before commissioning, without altering
independent protections. Do not reconnect or defeat mains safety devices.

    sudo ratos-kalico-commissioning install-z --heaters-isolated --z-wiring-verified --relay-output-disconnected --independent-power-off
    sudo systemctl start klipper

After the service reaches Ready with no MCU/TMC errors, use Mainsail console.
Only with the bed attended and a usable independent power-off:

    RATOS_Z_ARM CONFIRM=1
    RATOS_Z_JOG DISTANCE=0.1

Confirm all three screws move the bed consistently; stop immediately on wrong
direction, binding, or loss of synchronization. The relative reference is
NOT homing. Positive travel direction is physically unverified. If safe,
an inverse 0.1 mm jog returns to the commanded starting position. Requests
are limited to 0.05–0.25 mm, 0.5 mm/s, ±0.5 mm relative envelope, 2 mm total
travel per arm. Group motor-off, idle timeout or shutdown invalidates the
group and requires an intentional restart; no raw individual motor buzz/enable
or regular G0/G1/G28 motion. M112 remains available. Do not rely on software
as the sole emergency stop. Never use the downloaded full config for printing
until separately commissioned.

The new grouped-motion module is tested with a mock shared queue and the build
checks the actual native parser/import. This does not prove physical motion
or driver current/direction. Do not mark the image print-ready.

### Phase 10E component refresh

Mainsail v2.20.0 (official archive SHA-256 verified), Sonar v0.2.1 (pinned commit, fast-forward), and conservative APT user-space upgrades from the Trixie repositories at build time. The existing RatOS theme, Moonraker configuration, Sonar configuration and network identity are retained. Kernel, bootloader, firmware and initramfs packages are temporarily held during the offline upgrade and released afterwards; pending upgrades are listed in `/var/log/ratos-kalico-deferred-upgrades.log`. No package removal or autoremove.

### Phase 10E — Update Manager: image-managed Kalico

Moonraker's normal installer/service is retained, with a service drop-in that loads a root-owned adapter generated from the exact pinned Moonraker source. Its Git checkout remains unchanged. The native `klipper` RPC key is preserved; Mainsail displays **Kalico (image-managed / pinned)** and the actual version reported by the connected host. The managed entry has no upstream update or recovery action; the displayed offered version is the locally pinned image version, not a check for newer Kalico releases. No disconnected or stale host version is invented. Other software/OS updaters keep their native behavior. A mismatched host identity remains visible as a real warning. `Update All` skips the managed runtime. For rollback, use the previous verified image, or remove the dedicated service drop-in and restart Moonraker (this restores the original Git updater and its warnings; do not use Recover/Update on Kalico). Do not update the pinned Moonraker source outside a reviewed image release; the launcher checks its exact module blob and fails closed if it changes.

### Phase 11 planned — Kalico version refresh

- Select the then-current tested upstream Kalico release/commit, record the exact commit and compare changes with the 10E pin. No floating `main` pin in the image.
- Rebase/test RatOS runtime compatibility (Beacon contact/proximity, mesh metadata reload, homing/Z-hop, hybrid kinematics, save/calibration, and postprocessor). Refresh the managed updater's recognized host version pin.
- Compile Linux MCU, Manta M8P v2 and Orbitool O2s (preserving the tested PD14 profile), and the native catalogue firmware variants from the same commit; record dictionary hashes and artifacts. Do not reflash Beacon with Kalico firmware.
- Identify installed firmware, verify dictionaries and protocol before commissioning; flash only when needed and explicitly requested. Back up the 10E image, selected configuration and calibration values; do not silently change personal overrides or board pin mappings.
- Build the ARM64 image on the user's Ubuntu VM only after approval. Requalify cold startup, then heating and motion on V-Core 3.2H; separately qualify any additional models. Retain the 10E image and matching MCU binaries as rollback.
