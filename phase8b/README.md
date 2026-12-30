# Phase 8B — Supervised cold sensor readings

Phase 8A's native fake-ADC test passed on the actual CM5. This incremental
phase creates a separate, temporary Kalico host instance with only two
MCU serial identities, none kinematics and two temperature_sensor inputs.
The Phase 8A review, full generated configuration and Phase 7J evidence
are revalidated first. No relay or UPS functionality is implemented. No
heater, motor, fan, Beacon, RatOS runtime extension, macros, or relay GPIO
is configured. No G-code commands are used. The existing Klipper service
must be inactive; the temporary instance is not connected to Moonraker
or KlipperScreen. Its socket and logs reside in a private directory.

**Electrical prerequisites:** all heater circuits (including bed heater
and SSR control) and motor outputs physically isolated; board supply
independently verified safe and appropriately protected, without relying
on relay software or the bypass; no exposed energized mains or wiring
work during the session. These are operator confirmations, not
electrical verification performed by software. The UPS and relay are
out of scope. No relay wiring changes or protection bypass are part of
this phase. Use a supervised test. Stop at unexpected temperature,
power behavior, or any unsafe condition.

This is the first actual native MCU configuration attempt, for ADC
inputs only. It is not a read-only identify test. Kalico's native connect
sequence may reset an MCU. A sensor-only MCU configuration can persist
after process termination and needs separate review before the next
MCU session. No firmware flash is performed. A failed test needs log
review, not automatic retry. The full RatOS runtime remains blocked.

```bash
sudo systemctl stop klipper

/home/pi/klippy-env/bin/python phase8b/read_cold_sensors.py \
  ~/ratos-phase8a-review-6hzir5xd/phase8a-audit.json \
  ~/ratos-phase7i-review-jkst99fv \
  ~/ratos-phase7j-preflight-zgbtzt0_/phase7j-preflight.json \
  --bench-isolated --independently-protected-supply
```

Optionally append `--ambient-c` with an independently measured room
temperature. Without that argument, the sensor readings are bounded
by the cold limits and checked for stability but are not independently
temperature-calibrated. If possible compare the displayed values with
an independent thermometer. Ten status polls are recorded; these are
not a guarantee of ten unique ADC samples.

The instance is stopped after the test or on an ordinary failure or
handled signal, and the temporary configuration is removed. Retain the
private directory's phase8b-audit.json and klippy.log. If the process
is forcibly killed or the machine loses power, inspect its state and do
not assume cleanup occurred. Keep the original preview service inactive
until the audit is reviewed and the current MCU state is understood.
No new image or GitHub Actions required.

Reference: [Kalico configuration checks](https://docs.kalico.gg/Config_checks.html)
and [Kalico API server](https://docs.kalico.gg/API_Server.html).

Local tests validate response handling, firmware identity checks and
the observation-only API allowlist; the actual native serial and
temperature session must be tested on Serge's isolated CM5 bench.
