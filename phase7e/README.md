# Phase 7E — Kalico firmware identification and Node 22

Phase 7E is still a non-operational RatOS preview. It keeps Configurator
v2.1.3 at 9a820c035a4f112a5c78087ab343b5523be62831, and the same Kalico
commit. Upstream v2.1.3 changed SciChart to 5.2.69 and requires Node >=22.
Install the official Node.js v22.24.0 ARM64 binary into an isolated /opt
directory, verifying its published SHA-256:
https://nodejs.org/en/blog/release/v22.24.0 .
Existing Debian Node and other MainsailOS services are unchanged.

The wizard reads a root-owned MCU report rather than running the legacy
boardVersion router. That router stops and restarts Klipper and its legacy
script resets MCUs. It stays denied, as do compilation and flashing HTTP
mutations. The Configurator service retains PrivateDevices=yes and all
previous sandbox settings. Reports are historical, not live USB status.
The serial identity and actual firmware dictionary are read once by an
explicit bench-only operator invocation. Version, app, observed MCU,
dictionary SHA and source revision match are distinct from a full
host/MCU protocol or operational compatibility test.

The two observed USB identities are supported initially. Existing
/dev/RatOS aliases are still useful and the report checks them, but a
missing alias does not prevent identification via the exact by-id link.
The code does not invoke MCU reset, AVR programmer leave, firmware
flashing, config commands, motion or heating. Opening serial may still
affect hardware. Physically isolate heater and motor outputs, and do
not use this procedure on a commissioned printer.

## Incremental installation on CM5 (preferred to save VM space)

Use this on a booted Phase 7C **with both UI1/UI2 repairs** or Phase 7D.
This does not backport the Phase 7D runtime to a Phase 7C image. Exact
source hashes are checked before changes. Run as pi from a checkout of
this branch:

```bash
bash phase7e/repair.sh
```

The script backs up affected sources and the existing Next build,
installs Node 22 separately, builds the new UI using existing locked
dependencies, verifies the four SciChart wasm files and the HTTP guards,
and changes only the Configurator systemd Node executable. It attempts
to roll back on failure. The firmware check is not run by the installer.
Allow at least 3 GiB free on the Pi. Retain the backup and previous
working boot media. Actual Node 22/Next and ARM64 tests remain pending.

## Run the actual check on the CM5

First physically isolate motor and heater outputs. Only on the preview
image without printer.cfg, ensure the printer cannot move or heat. Then:

```bash
sudo systemctl stop klipper
sudo ratos-kalico-firmware-review --bench-isolated
```

The two reports appear in /var/lib/ratos-kalico-firmware-review/.
The checker refuses an active Klipper service, unexpected configuration
or serial identity. It does not start/stop services itself. If a board
cannot be identified, the old report is removed before the attempt.
Return to the existing SSH-tunneled Configurator wizard and select
Refresh firmware report. The wizard does not flash and is still
review-only. Restore the preview host service manually after checking:

```bash
sudo systemctl start klipper
systemctl is-active klipper moonraker ratos-configurator KlipperScreen
```

A matching MCU and firmware commit is **not** proof of full protocol,
pin mapping or electrical compatibility. No physical firmware checks
were performed during development.

## Isolated firmware compilation on the Ubuntu VM, no image build

Optional, after identifying installed versions. Install the cross
compiler packages if missing:

```bash
sudo apt install gcc-arm-none-eabi binutils-arm-none-eabi libnewlib-arm-none-eabi
bash phase7e/compile-candidates.sh ~/RatOS-Kalico-builds/firmware-7e-$(date +%Y%m%d-%H%M%S)
```

The script builds two pinned-source candidates in a new directory, never
the live Kalico tree. The original board Kconfigs are hash-checked and
make olddefconfig must resolve to the expected chip, USB serial ID,
clock and application address. The Orbitool source config has a stale
derived MCU field; the resolved Kconfig must match the observed
STM32F072 before building. The script records binary and dictionary SHA
values for review. These binaries are **not authorized for flashing**.
Manual DFU and automatic flashing remain unqualified and blocked until
the actual identification and compilation results are reviewed.

## Full ARM64 image (optional)

On VM, keep the original archive. No GitHub Actions:

```bash
bash phase7e/validate.sh
bash phase7e/build-local.sh \
  ~/RatOS-Kalico-builds/base/input.img.xz \
  ~/RatOS-Kalico-builds/phase7e-$(date +%Y%m%d-%H%M%S)
```

Full build inherits Phase 7D and therefore all existing runtime guards.
The overlay build checks the new read-only API, denies old boardVersion
and firmware mutation endpoints, and verifies SciChart assets. It does
not touch a physical MCU. The static validation and hash-gated pinned
source composition were tested during development; the full image build,
cross compilation, browser chart rendering and actual serial checks
were not performed.
