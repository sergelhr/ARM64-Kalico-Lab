# Phase 8C1 — Physical X/Y switch observation

Phase 8B passed on the actual CM5: bed 18.26–19.39 C and PT1000
18.32–18.43 C during ten status polls. Owner reports X switch connected,
Y not yet connected, and fans connected/running. Heater and motor
outputs remain isolated. The same switch may be used for the Y test
after the X test.

The temporary native Kalico session uses only the selected switch input,
both known MCU identities, none kinematics and a native gcode_button
with empty press/release templates. It retains the original generated
pin properties: X Orbitool PA2, Y Manta PF3, neither inverted nor with
an explicit internal pull-up. A report of reversed logical polarity is
useful evidence, not proof of correct endstop behavior. The BTT reference
config uses an explicit pull-up on PF3; therefore no automatic polarity
or pull-up change is made if the switch does not respond. Verify actual
wiring and board input before any alteration.

No gcode is sent, no fan PWM or tachometer is tested, no heaters,
motors, probe, relay, UPS or RatOS extensions are activated. The native
button input has a 20 ms debounce test setting. It does not configure
actual stepper endstops or test homing. Each test observes two manual
press/release cycles and records the physical-to-logical mapping. Native
MCU configuration may remain until reset, and Kalico may reset boards
during connection. No firmware flashing.

Only use the existing protected, electrically isolated bench setup,
with all heater and motor outputs isolated. Stop the original preview
Klipper service. Run as pi from the private checkout:

```bash
sudo systemctl stop klipper
/home/pi/klippy-env/bin/python phase8c/check_switch.py x \
  ~/ratos-phase7i-review-jkst99fv \
  ~/ratos-phase7j-preflight-zgbtzt0_/phase7j-preflight.json \
  ~/ratos-phase8a-review-6hzir5xd/phase8a-audit.json \
  ~/ratos-8b-r037d4tn/phase8b-audit.json \
  --bench-isolated --independently-protected-supply
```

Stand near the switch and follow five prompts (RELEASE, PRESS, RELEASE,
PRESS, RELEASE); hold each position until the next prompt. There is a
4-second settling interval before each set of five status polls. A report
appears in ~/ratos-8c-x-*/phase8c-audit.json plus private logs.

If transferring the switch to Y, shut down the CM5 cleanly and isolate
all printer and USB power before changing connectors. Verify the pinout,
signal voltage and wiring against both board diagrams; a plug fitting
does not establish electrical compatibility. After safe reconnection,
boot with the same isolation, stop the preview service, and run exactly
the same invocation replacing the argument x with y. Do not reconnect
or remove switch or other printer wiring while energized. Report both
results before continuing to fan or motor commissioning. If the switch
does not alternate or a test fails, retain the log and review the wiring
and input properties; do not home.

References:
- [BTT Manta V2 generic configuration](https://github.com/bigtreetech/Manta-M8P/blob/master/V2.0/Firmware/generic-bigtreetech-manta-m8p-V2_0.cfg)
- [Kalico gcode_button status](https://docs.kalico.gg/Status_Reference.html)
- [Kalico native gcode_button code](https://github.com/KalicoCrew/kalico/blob/d13618c659f49b1a9235c80a5b16fc4cc6967952/klippy/extras/gcode_button.py)

No image build or Actions. Tests only cover configuration allowlists,
mocked state validation and transition evaluation locally; actual
switch response must be observed on the CM5.
