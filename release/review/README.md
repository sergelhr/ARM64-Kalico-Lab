# Phase 10E review endstop display

In the pinned RatOS Configurator, `ConfirmToolhead` renders cached
`xEndstop.badge` and `yEndstop.badge` objects. Selecting a different MCU can
leave these objects with the old board's name. Upstream serialization stores
endstop IDs and board IDs separately; the server reconstructs endstops from
the selected boards. Thus this review display can disagree with correct
generated pin mappings.

The display-only patch derives both labels using the existing
`xEndstopOptions` and `yEndstopOptions` and the final parsed printer/toolhead
selection, also using the correct tool number. It does not change endstop
IDs, board IDs, generated configuration, or firmware. An unknown option is
displayed as unavailable rather than showing the old badge.

Tests cover Manta/Orbitool vs stale Octopus/EBB42, changed board selections,
physical and sensorless options, T0/T1, missing toolboard, and non-mutation.
The image pipeline runs the TS regression against the pinned upstream options
before its existing Next.js build; static patch tests run independently.

## Independent Save & Apply preparation fix

The integrated qualifier checks actual USB symlink resolution. Its preparation
unit previously used PrivateDevices=yes, hiding /dev/RatOS and /dev/serial.
The preparation unit now uses DevicePolicy=closed without any DeviceAllow,
so it can resolve host path metadata but cannot open physical devices.
Other unit restrictions, including the cold qualification's limited ttyACM
access and the PrivateDevices settings for prepare-live/native, are unchanged.
No USB identity, pin or cold-start comparison is bypassed.
