# Phase 10 — native hybrid XY commissioning

The V-Core 3.2H selection uses the full native Kalico hybrid CoreXY
configuration with four XY motors and three Z motors. This release adds
a native-parser check on the **generated** four-XY configuration and a
read-only inspection utility for the live selection. It does not create any
fake homing or movement macro, and Z's earlier physical test is not a
substitute for XY commissioning.

## Fresh image

Build from the original verified MainsailOS archive using release/build-local.sh.
The last overlay builds the full catalogue firmware menu, persistent
candidate Save, and integrated Save & Apply. It also installs the kernel
performance governor. No previous physical report, configuration, firmware
cache or LAN credential is copied. Klipper remains disabled at boot. The
build performs no flash, heating, homing or movement; pinned commits remain.

Fresh setup, on the CM5 as pi (DHCP address detected automatically; pass the actual private IPv4 as the optional argument if more than one exists):

    cd /usr/local/share/ratos-kalico-release
    sudo bash release/lan/install.sh

For Phase 11, open http://ratos-kalico.local/configure/wizard
(or the printed IP URL) without a login. Earlier Phase 10E images used HTTPS
with a per-device password. For a build
with `--printer voron`, use ratos-voron.local instead. Select V-Core 3.2H 400, Manta M8P v2 and
Orbitool O2s T0. Save & Apply is available immediately, without rebuilding
the Configurator on the Pi. Keep heaters, motors and relay signal physically
isolated, with independent protection and stable supply, for this attended
first startup. Clicking saves the exact selection, runs the private pinned
qualifier, compares the native include layout, then starts normal Kalico
and observes eight cold samples. Failure retains diagnostics and refuses
activation or rolls back. First activation only for this reviewed V-Core;
Voron and other selections remain candidate-save only.

The Manta firmware already installed on the owner's board uses PD14.
Do not reflash it merely to use this image. The next image's Manta-only
compiler and dictionary check restore the pinned upstream PD14 profile by
default, matching the owner's declared relay setup. Other boards are
unchanged. Compiling never modifies a board; actual USB flashing is skipped
when the compiled dictionary exactly matches. Matching source alone is not
proof of matching firmware. No relay or UPS activation is added to host config.
Avoid firmware operation until USB and power stability have been resolved.

## Existing working V-Core (no reflash required)

The already applied native full RatOS configuration contains the four XY
steppers. The user has observed Z direction and 1/5 mm travel; PID control
was observed separately. Keep the current calibrated printer.cfg and
RatOS.cfg backup. Do not rerun first activation on this installation.

Once the belts and wiring are mechanically complete, read the current
configuration from Moonraker on the CM5:

    python3 /usr/local/share/ratos-kalico-release/release/phase10/xy_review.py

For an existing image without the installed script, transfer the Phase 10
source together with phase7h/audit_candidate.py and fan-reference.json
from the repository, preserving the directory layout.

The check displays actual direction polarity, pin aliases, current,
microsteps, rotation distance, native kinematics, heater readings and
homing state. A passing result means only that the reviewed configuration
matches. It is not a motor or endstop test. If a deliberately customized
direction/current differs, review it rather than overwriting it.

Use the native RatOS commissioning workflow and its existing
STEPPER_BUZZ / direction checks after belt routing/tension, motor
installation and clear travel are verified, with an attended operator,
physically isolated heaters, independent power-off and no automatic homing.
First review the four UART registers with DUMP_TMC; only then perform
individual native motor direction checks one at a time. Never use a
software position reset to pretend the toolhead is homed or begin a print.
Correct personal direction/calibration overrides in printer.cfg, not
generated RatOS.cfg. No force_move enable or motion is requested in this
release. Leave the existing USB arrangement unchanged pending troubleshooting.
