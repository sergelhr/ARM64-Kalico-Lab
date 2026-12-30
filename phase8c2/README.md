# Phase 8C2 — Cold fan commissioning

X and Y switch transitions passed on the actual CM5. Use the same
protected bench setup, no heaters or motors electrically connected,
and correctly matched fan supply voltages and wiring. The hotend is
cold. Keep fingers and objects away from fans; observe the test and stop
if anything stalls, overheats or behaves unexpectedly. No relay or UPS
changes are made.

## Manufacturer correction and conservative voltage

- Orbitool O2s 4-wire part fan: original 25 kHz, PB0, enable PB14,
  tach PA14, original max power. Part fan voltage is set by the
  board's hardware jumper; verify against the fan label and datasheet.
- Orbitool O2s hotend fan: manufacturer specifies the DC-DC converter
  command frequency of **10 kHz** (0.0001 seconds), rather than inherited
  RatOS 25 kHz. Owner requested 10 kHz and a conservative max_power
  of 0.5 because the actual fan voltage is not yet verified.
  Manufacturer specifies max_power 0.5 for 12 V and 1.0 for 24 V, so
  do not exceed 0.5 until the fan rating is independently verified.
  This is a duty limit, not a measured voltage guarantee. The native
  software-PWM shutdown setting is independent of max_power; set
  shutdown_speed=0 for this cold, heater-isolated bench test. Do not
  reuse this fault behavior as a production hotend configuration.
- Manta controller fan PF6: keep at 100% during the sweep (no tach
  configured); operator must visually confirm rotation. It can briefly
  stop during native reset/initialization.

The original Phase 7I candidate is not edited. A temporary private
fan_generic configuration contains only three fan controls and both
known MCU identities, no heater, motor, probe, macro, relay or UPS
control. The only G-code mutation sent is an allowlisted SET_FAN_SPEED
at specific speeds. The local native process is separate from Moonraker.
One startup socket loss may be retried after a logged native MCU CRC
restart (as observed switching X and Y). No reconnect is attempted
during active fan testing. A native MCU reset can apply firmware-defined
initial pins, including Manta PD14; relay operation is not part of this test.

Each toolhead fan is swept through full authorized duty, reduced duty,
full authorized duty, then zero. Logical hotend 100% is capped at
50% PWM, logical 80% at 40% duty. The test records RPM and requested
and effective power. If the tachometer reports no rotation at a
nonzero step, the test stops that fan; do not increase the voltage to
force a result. RPM does not prove absolute voltage or correct pulses
per revolution. A successful sweep does not certify heating or motor
operation. After the test or ordinary failure, the script attempts to
stop the part and hotend bench fans and keep the controller fan at full
speed, and stops its private Klippy instance. Actual pin state can persist
until MCU reset; visually verify the fans and leave heaters isolated.

References: [O2S official documentation and Klipper config](https://github.com/LorinczElectronics/Orbiter-Toolboards/tree/main/Orbiter%20O2S%20Toolboard),
[Kalico fan configuration reference](https://docs.kalico.gg/Config_Reference.html).

## CM5 execution

```bash
sudo systemctl stop klipper

/home/pi/klippy-env/bin/python phase8c2/check_fans.py \
  ~/ratos-phase7i-review-jkst99fv \
  ~/ratos-phase7j-preflight-zgbtzt0_/phase7j-preflight.json \
  ~/ratos-phase8a-review-6hzir5xd/phase8a-audit.json \
  ~/ratos-8b-r037d4tn/phase8b-audit.json \
  ~/ratos-8c-x-fgal79ah/phase8c-audit.json \
  ~/ratos-8c-y-33qbt93v/phase8c-audit.json \
  --bench-isolated --independently-protected-supply --fan-power-wiring-verified
```

Return terminal output and ~/ratos-8c2-fan-*/phase8c2-audit.json.
No new image or GitHub Actions. Local validation covers the exact
generated configuration, mock command/response and startup reconnect;
actual electrical and RPM observations are pending.
