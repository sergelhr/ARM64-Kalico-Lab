# Phase 8A — First cold-sensor commissioning preparation

Phase 7J passed on the CM5 (owner-reported output). The first stage of
Phase 8 separates passive temperature sensing from the full RatOS runtime.
The actual Phase 7I fan-corrected wizard bundle stays intact. The minimal
sensor-only review is extracted from that bundle: no heaters, motors, fans,
drivers, probe, macros, GPIO output, power relay, or includes.
The serial endpoints in the candidate text are intentionally unusable
placeholders. No service is stopped, started or reconfigured; the guarded
RatOS runtime and Configurator remain unchanged. No operational
printer.cfg is created.

## Actual reviewed sensor configuration

| Sensor | MCU input | Type | Pull-up |
|---|---|---|---|
| Bed | Manta PB1 | Generic 3950 | 4700 ohms (native default) |
| Rapido 2 UHF | Orbitool T0 PA1 | PT1000 | 2200 ohms |

These are configuration-derived values, not verified wiring. The cold
review specification uses 0–60 C bounds exclusively for a future
no-heating test. It is not a printing temperature configuration.

The native Kalico sensor classes are exercised using fake ADC pin objects.
The installed implementations are checked against the pinned source hashes.
The native Generic 3950 and PT1000 registrations, room-temperature
conversion, callback/status path and configured ADC bounds are tested.
Synthetic -5 C and 70 C samples must be reported outside the cold window.
The mock checks that Kalico asks for four consecutive range-check failures;
it does not simulate or claim real MCU shutdown handling. No measured
temperatures, real ADC, full MCU config/scheduling or hardware tests occur.

[Kalico config reference: none kinematics and temperature sensors](https://docs.kalico.gg/Config_Reference.html).

## Power boundary

Owner confirms galagithub/btt_relay_os alternative firmware; the actual
flashed binary/version remains unknown. Relay safety wiring is temporarily
bypassed, and BTT UPS 24V V1.0 was previously wired but is now disconnected.
Do not use the bypass as a normal operating mode. Do not reconnect or
alter mains circuitry while energized. Have normal relay protection and
wiring verified by a qualified person before any physical commissioning.
Alternatively, a physically isolated appropriately protected low-voltage
bench setup can be reviewed separately, with mains heater and all actuators
electrically isolated. The UPS stores energy after power-off; isolate and
verify discharge before handling.

The reviewed [alternative relay source](https://github.com/galagithub/btt_relay_os/blob/1b54e6beaf3ffcac24546ed0409559405663addd/src/main.c)
has a documentation/code discrepancy: the recovery timer macro uses the
stop-delay constant rather than the separate recovery-delay constant.
Neither timing nor installed binary behavior is independently verified.
The UPS [manufacturer manual](https://www.electronicscomp.com/image/catalog/BTT-UPS-24V-V1.0-Manual-2019-11-29-1.pdf)
describes temporary stored energy and power-loss detection, not a
guaranteed CM5 shutdown UPS. Do not assume adequate hold-up time under
Manta/CM5 load. Automatic shutdown, restart and power-loss resume remain
disabled. No relay GPIO or UPS pin is allocated here.

## Run Phase 8A on the CM5

Run unprivileged from the private checkout with the existing Phase 7I
directory and Phase 7J output. For the reported directories:

```bash
/home/pi/klippy-env/bin/python phase8/prepare_cold_bench.py \
    ~/ratos-phase7i-review-jkst99fv \
    ~/ratos-phase7j-preflight-zgbtzt0_/phase7j-preflight.json
```

The script verifies the historical Phase 7J report, exact original and
candidate data, native includes, existing preview guard, and reviewed
sensor inputs. The result is a private JSON report in
~/ratos-phase8a-review-*/phase8a-audit.json. Send this to review.
No new image or Actions workflow is necessary.

## Next stages (not enabled)

1. 8B: qualified electrical isolation/restoration and supervised cold
   sensor connection; observe both temperatures without heater outputs.
2. 8C: physical endstop and fan verification, independent of homing or heaters.
3. 8D: individual motor/driver identification after mechanical completion.
4. 8E: heater safety and PID commissioning, then Beacon contact calibration.
5. 8F: full RatOS runtime and macro lifecycle with actual hardware evidence,
   and controlled printing only after the preceding gates.

The actual machine may require an altered order after electrical inspection.
