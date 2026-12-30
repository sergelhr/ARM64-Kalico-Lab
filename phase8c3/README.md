# Phase 8C3 — Orbiter Smart Filament Sensor

Cold, input-only test using the reviewed V-Core 3.2H configuration.
Owner reports the controller fan visibly spinning and identifies the hotend
fan as Sunon KDE1204PFV2 (12 V). The observed cold PWM sweep is a pass
only if the saved audit validates. Retain the 10 kHz / 0.5 maximum
duty for the 12 V hotend fan in future review candidates. The bench fault
duty of zero is **not** qualified for a live hotend. No existing installed
or review configuration is edited here. The hotend fan's production
electrical and shutdown cooling behavior remain unqualified.

The two input pins are derived from the exact wizard candidate:
- PA8: filament presence, pull-up, non-inverted.
- PA9: unload / tangle input, pull-up, non-inverted.

The manufacturer's smart sensor shares a signal for the unload button
and tangle detection. Test only manual insertion/removal and the button;
do not apply tangle force. Verify that each signal changes independently.
No actual filament-switch runout handling, printing, extrusion, heater,
fan, relay, UPS or RatOS macros are enabled. The native firmware can
apply its own initial pin settings when restarting, as in previous tests.
Keep heaters and motors disconnected, the hotend cold, the independently
protected supply in place, and stop if any unexpected behavior occurs.
The fans may stop when the native MCU configurations change. No wiring
changes are performed during this test.

Each prompt gives seven seconds by default to establish and hold the specified
state. Use `--action-seconds 20` for easier manual handling (7–30 seconds supported).
A prior observed attempt showed both physical signals switching, but the first
insertion was registered in the subsequent prompt, so the strict audit did
not pass. Do not waive that audit or infer that the full sequence passed. Insert filament only enough to activate the sensor, not into
the cold hotend. The test samples throughout each window to detect an
unload pulse as well as a held unload signal. Expected physical polarity
and independence are validated without any arbitrary G-code. A failed
observation retains the audit, with no automatic polarity changes.

Use the same CM5 repository directory as Phase 8C2:
```bash
sudo systemctl stop klipper
/home/pi/klippy-env/bin/python phase8c3/check_filament.py \
  ~/ratos-phase7i-review-jkst99fv \
  ~/ratos-phase7j-preflight-zgbtzt0_/phase7j-preflight.json \
  ~/ratos-phase8a-review-6hzir5xd/phase8a-audit.json \
  ~/ratos-8b-r037d4tn/phase8b-audit.json \
  ~/ratos-8c-x-fgal79ah/phase8c-audit.json \
  ~/ratos-8c-y-33qbt93v/phase8c-audit.json \
  ~/ratos-8c2-fan-zxy3gvqu/phase8c2-audit.json \
  --bench-isolated --independently-protected-supply --controller-fan-observed
```
Return the output and the report path. All runtime activation guards remain.
No image build is needed. See [manufacturer documentation](https://www.orbiterprojects.com/smart-sensor-for-orbiter-v2/)
and [O2s pin configuration](https://github.com/RobertLorincz/Orbiter-2-Smart-Sensor/blob/main/Klipper%20Config/Orbiter2_SmartSensor.cfg).
