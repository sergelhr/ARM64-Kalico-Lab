# Enable Configurator Save and firmware controls on an existing consolidated image

No full image rebuild needed. This is an incremental installer for
STAGE=consolidated-arm64-commissioning and the pinned Configurator/Kalico
commits. It backs up and rebuilds the Configurator only and checks the actual
HTTP save and restricted routes. It installs ARM cross compiler packages and
dfu-util if needed. About 4 GiB free required. The installer does not flash,
apply printer.cfg, restart Klipper, or expose USB or sudo to the web service.

## Install

On the VM whose repository is already authenticated:

    cd ~/RatOS-Kalico-consolidated
    git fetch origin kalico/consolidated-arm64
    git switch --detach FETCH_HEAD
    scp -r release/controls pi@192.168.1.123:~/ratos-controls

On the Pi, as pi:

    bash ~/ratos-controls/install.sh

Keep the printed backup. Reload the existing SSH-tunneled Configurator wizard.
The final step now has **Save configuration on Pi** and **Download review JSON**.
Each new snapshot has its own directory below
/var/lib/ratos-kalico-preview/data/saved-configurations, contains the generated
files and review.json, and does not change the live printer.cfg, activate macros,
or restart Klipper. The shared RatOS templates remain in the pinned Configurator
checkout. This is not a full standalone config bundle for a different install.

## Firmware

Select Manta M8P v2 or Orbitool O2s T0 in the setup wizard. Compile firmware
builds the locally installed pinned Kalico Git source in private scratch
storage, validates the board configuration and dictionary, and leaves the
result in /var/lib/ratos-kalico-preview/data/firmware/<board>. The Manta candidate
removes the upstream PD14 initial pin (no power-relay control). Existing MCU
firmware is not changed by this process. Download returns the binary with
the SHA256 shown. Other boards and additional toolheads are not supported
by this firmware menu yet.

## Original direct Orbitool O2s USB workflow (superseded by current update below)

On an already-installed controls image, copy this full directory to the CM5
and run `bash upgrade-usb.sh` as pi. Supports both older firmware menus; no
need to install the intermediate timed-authorization update first. Fresh
controls installations also include the direct workflow.

The Install/Upgrade scripts do not start a firmware operation. They enable a
local socket-activated service that only accepts confirmed operations from the
pi account for the exact LDO Orbitool O2s T0 identity. The Configurator remains
sandboxed with no direct USB or sudo access.

1. With the printer idle, Klipper stopped, heater and motor outputs isolated,
   and relay signal isolated, leave the Orbitool connected in normal USB mode.
2. Select O2s T0 in the setup wizard. When Klipper is connected, installed
   firmware is read from Moonraker. Otherwise confirm isolation and click
   **Detect installed USB firmware**. This sends only the MCU identify
   exchange. The actual firmware version, MCU and source match appear in the
   wizard; the timestamp identifies when the USB report was obtained.
3. Compile the candidate and verify the isolation checkbox. Click
   **Automatic USB flash** and confirm the explicit write. There is no terminal
   arming, countdown, BOOT/RESET button or manual DFU selection. If the
   installed firmware dictionary matches the candidate, no write is made.
4. Otherwise the service validates the exact selected board and hash,
   transitions the device into its USB bootloader and verifies the same
   physical port and chip/flash layout. It writes the approved application
   image and validates the firmware dictionary after USB reconnection.
   No blind retries; Klipper remains stopped.

In the original rollout, Manta M8P v2 retained the manually authorized DFU workflow; the update below replaces that menu. All printer activation, heater, motor, relay and UPS functions are
unchanged. No additional MCU support is added.

Upstream reference: RatOS Configurator pinned 9a820c03
`configuration/boards/ldo-orbitool-o2s/{board-definition.json,flash.sh}`
and `configuration/scripts/flash-path.sh`; Kalico pinned d13618c6
`scripts/flash_usb.py` (STM32F072 and 1200-baud entry).

The local tests exercise request rejection, board/port checks, exact binary
approval and the matching-dictionary skip path. The installer performs real
HTTP and socket checks using deliberately invalid requests; it does not touch
hardware during these smoke tests. Actual O2s USB flashing was subsequently verified on the CM5 by the operator.

## Direct USB update for both enabled boards (2026-12-24)

After the successful real O2s write/read-back reported by the operator,
the Manta M8P v2 uses the same restricted root broker and read-only identity
worker. Existing O2s installations can run `bash upgrade-both.sh` (or
`bash upgrade-usb.sh`, which delegates automatically). Fresh installs apply
both menus. This only rebuilds/restarts the Configurator and updates its
broker, not Klipper or the MCU. The installer preserves a rollback backup.

Both exact board profiles can detect installed firmware, compile/download a
pinned Kalico candidate and perform explicit USB flashing without a timed
terminal authorization. If a freshly refreshed USB report matches the
candidate dictionary, the flash button reads **Firmware already matches**
and is disabled. A different board or firmware can be re-identified with
**Detect installed USB firmware**. The broker independently checks the
dictionary and skips a matching board even if the UI report was stale.

The Manta application address is 0x08020000 with a 512 KiB or 1 MiB DFU flash map (the user's board reported 8×128 KiB);
O2s T0 is 0x08000000 with a 128 KiB map. The application candidate does not
include the power relay startup pin. Keep heaters, motors and relay signal
electrically isolated and Klipper stopped, as with the already tested O2s
workflow. No automatic reboot, Klipper start, or activation of printer.cfg.

The Manta direct USB path was physically flashed and verified by the operator on 2026-12-24, after accepting its documented 1 MiB ROM DFU map. The O2s T0 was also physically flashed and verified. Upstream's pinned board definition allows
automatic flash, and its flash.sh calls RatOS's flash-path.sh.
The pinned Kalico scripts/flash_usb.py supports STM32H7 and STM32F072.
If the board fails to automatically transition to DFU, no write occurs.

`board-catalogue-review.json` inventories the upstream board definitions
and firmware configuration metadata as a basis for later board-specific
ports. It grants no permissions. In particular upstream O2s lists F042
whereas the operator's O2s is F072; RP2040, AVR, LPC, vendor firmware,
SD/bootloader-only or upstream auto-flash-disabled entries must not be
treated as interchangeable STM32 DFU targets. The original direct release supported only Manta M8P v2 and the physically identified O2s T0; see the catalogue extension below.


## Catalogue firmware menu

After installing the two-board direct controls, transfer the complete
`release/controls` directory and run `bash upgrade-catalogue.sh` as pi.
The installer regenerates the catalogue from the pinned RatOS commit and
compares every definition and Kconfig SHA256 with the committed catalogue,
backs up the UI, rebuilds only the Configurator, and replaces the firmware
socket service handlers. It reloads exact udev rules without triggering
devices. Existing connected devices gain new aliases on re-enumeration;
the previously tested Manta and O2s aliases remain unchanged. No firmware
operation, Klipper start/stop, printer activation or relay action occurs.

The 49 actual selectable RatOS board definitions produce 66 profiles with
the native RatOS T0/T1 suffixes. The separate Beacon directory has no
RatOS MCU build definition; Beacon continues to use its vendor firmware.
The generator distinguishes a board's real definition ID from its folder
(SB2209/SB2240 and the Linux host MCU have different IDs).

* Every profile gets the pinned, unprivileged Kalico compile/download
  route, preserving its BIN, UF2, ELF or Intel HEX output format.
* 42 profiles are eligible for automatic STM32 USB flashing after exact
  runtime identity, isolation confirmation and flash map checks. The two
  physically validated boards keep the original compiler/flash path.
  All other automatic profiles are implementation candidates, not
  hardware-qualified.
* 24 profiles use board-specific manual installation: RatOS
  auto-flash-disabled STM32, RP2040 BOOTSEL/UF2, Katapult BIN, LPC/SD,
  AVR, non-native UART, Prusa-specific bootloader, or Linux host ELF.
  Some RP2040/other profiles support automatic flash upstream, but those
  separate transport adapters are not yet integrated in our broker.
  The wizard does not run upstream root scripts blindly, so these show
  the correct download format and manual steps, not an unsafe generic
  automatic write. There is no timed terminal authorization.
* Native USB detection is available for all native USB profiles, including
  manual-update profiles. Other interfaces show a matching connected
  Klippy object's version when available.
* A compiled dictionary matching the last USB identification disables
  flash; the broker independently matches again before any actual write.
* The original Manta relay-free PD14 override and O2s F072 processor
  selection are preserved. Other upstream startup pins are preserved for
  candidate generation but inhibit generic automatic STM32 flash.
  The old Mellow RP2040 Kconfig choices are translated to pinned Kalico
  RPXXXX choices and validated after olddefconfig.

The optional cross-toolchains for less common architectures may not be
present on the image. On the Pi install only when needed:
`sudo apt-get install --no-install-recommends g++ gcc-avr binutils-avr avr-libc`.
ARM builds already require the installed arm-none-eabi suite. No
compiler packages are installed by the catalogue upgrade itself.

The local validations check all 66 pinned raw configurations, catalogue
resolution, unknown IDs, physical port, MCU capacity and erase alignment,
candidate hashes, matching dictionary skip, old UI preservation and
manual-method rejection. New architecture compilation and real board
flashing remain to be tested on hardware; the installer runs the actual
Next.js build and read-only HTTP/socket smoke tests on the Pi.

For a compile-only architecture sample on the Pi:
`python3 check-catalogue-builds.py`. Use `--all` for every profile, or
provide exact board IDs. This may take substantial CPU time and storage;
the matrix never writes to devices.
