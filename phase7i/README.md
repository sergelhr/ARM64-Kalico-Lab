# Phase 7I — Owner fan overrides and persistent Beacon alias (review-only)

Phase 7H completed on the CM5: all 66 reference checks passed, all 24
include hashes were recorded, and the Manta, Orbitool and Beacon aliases
resolved to their expected observed devices. The previous firmware bench
tests remain read-only historical checks, not physical commissioning.

## Custom candidate

Run this stage on the existing CM5; no image, Next build, firmware flash,
GitHub Actions or device motion is required for the candidate review.

1. Keep the printer inactive; live runtime loader and Configurator device
   isolation guards remain in force. Use the corrected Phase 7H JSON with
   Orbiter 2.5, Rapido 2 UHF PT1000 and Orbiter Smart Sensor, together with
   the final 66/66 Phase 7H audit.
2. Run the exact Beacon alias installer/verifier and the review tool as pi:

```bash
bash phase7i/beacon-alias.sh
/home/pi/klippy-env/bin/python phase7i/prepare_candidate.py \
    ~/ratos-kalico-phase7h-review.json ~/phase7h-audit.json
```

If the existing Beacon rule is identical, it is retained without any
udev trigger. Conflicting rules or alias targets are rejected. Only the
known USB identity is considered and no serial port is opened.

The candidate script checks the previous audit's bundle and exported-file
hashes, re-parses the current original include tree using the actual
pinned Kalico parser and compares all include hashes. It appends only the
legacy reviewed fan options, verifies that the resolved and raw config
deltas are restricted to those options, and requires all 66 reference
checks again plus exclusive ownership of all six reviewed fan pins among
explicit physical pin options. This is not exhaustive electrical or pin
mux validation. No runtime objects or hardware are created. Controller
fan is already correct. Output is a new private directory under the pi
home with:

- original-phase7h-review.json (unchanged input)
- original-phase7h-audit.json (unchanged input)
- phase7i-candidate.json (review-only, not a live configuration)
- fan-overrides-review.diff
- phase7i-audit.json

No permanent machine-loadable printer.cfg or RatOS.cfg is created. Do
not copy the candidate files into printer_data/config, enable heaters,
or home/move the printer. Send phase7i-audit.json for the next review.

### Fan changes from the previous backup

Part fan keeps PB0 PWM, PB14 enable and PA14 tachometer, restores the old
explicit software PWM, 2 pulses/revolution and shutdown speed 0. Hotend
fan adds the old inverted PB15 polarity and PB12 tachometer with pull-up,
2 pulses/revolution, poll 0.0005 s. The selected generated hotend fan
cycle time is retained and still needs electrical confirmation. Controller
fan PF6 is not changed. All settings are a comparison against the user's
old configuration, not a claim about actual fan voltage or wiring.

### Power control / watchdog (not restored)

The old backup's printer_power output uses PD14, value=1 and
shutdown_value=1. The SHUTDOWN_PRINTER macro first turns heaters off and
waits for both temperatures to be below 40 degrees C, then requests
printer power off, delays, and invokes a remote machine-shutdown method.
That ordering could be unsuitable if the relay cuts CM5 power before Linux
can shut down. The earlier DFU session was interrupted by the watchdog.
There is insufficient evidence of the actual relay wiring, polarity,
boot/failure behavior, independent protection and whether the CM5 has a
separate supply. Review those with the owner before constructing a
commissioning plan; no output, macro, watchdog bypass, or remote shutdown
call is added here. The old hotend-power telemetry is also not restored
automatically. Heater limits, PID and physical behavior remain unverified.

## Optional Mainsail sidebar navigation repair

The loopback-only Configurator is accessed via an SSH tunnel, so its
original sidebar Mainsail link to slash resolves to the local Next.js
origin, not the printer's Mainsail front end. Continue accessing the
Mainsail page directly, or optionally rebuild only the Configurator once
with the explicit LAN URL of your printer:

```bash
bash phase7i/repair-navigation.sh http://192.168.1.123/
```

This is an example LAN address; provide the actual
address when different. The repair patches only the installed sidebar,
backs up previous source and build, validates the export API and blocked
routes, and attempts rollback on failure. It requires the already
installed 7H download hotfix and 3 GiB free. No new public listener or nginx
route is added. This per-installation URL is not included in the common
image. No image or GitHub Actions required.

## Future image overlay (not built in this phase)

phase7i/assemble-overlay.sh extends the latest complete Phase 7E base
overlay with a Beacon Rev H model alias; qualification requires exactly one verified probe. It only installs
the rule during image build, never probes or triggers the build host's
devices. The resulting fresh preview base would still require target-side
7G and 7H checks and all subsequent review steps. Phase 7I does not
publish a fresh image or bake in physical test reports.

## Local validation

Run phase7i/validate.sh in the existing checkout. The tests exercise
append-only behavior, exact audited bundle matching, rejection of
unrelated changes and fan pin collisions through aliases, immutable
output directory creation, include drift, local navigation origin checks
and optional pinned native parser fixture. Development also reconstructed
all 24 actual include files from the exact pinned sources and earlier
patches and matched their hashes to the final owner's Phase 7H audit.
The actual exported candidate was parsed before and after the seven
reviewed fan-value changes using Kalico's native parser, and the six fan
pin ownership checks passed locally. Physical serial path checks and the
target's full rerun remain required; hardware was not activated or tested.
