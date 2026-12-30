# Phase 8D1 — Offline TMC driver review

All seven TMC2209 drivers are reported installed; the owner also says
some motor/heater outputs are now connected. This phase is **offline**.
It does not stop or start a service, load a machine configuration, open
a UART/USB device, issue GPIO/driver commands, heat or move anything.
No relay or UPS interaction. The strict 8C3 sequence did not pass because
the first insertion was late. Preserve that failure flag while checking
the observed independent presence/removal and unload-button transitions;
the owner accepted continuing the development review.

The original 7I wizard candidate and its native includes are revalidated
and compared with the following driver inventory. These are proposed
settings, not verified wiring or authorized current limits.

| Motor | Chip | UART | STEP | DIR | ENABLE |
| --- | --- | --- | --- | --- | --- |
| X | TMC2209 | PC13 | PE6 | PE5 | !PC14 |
| X1 | TMC2209 | PG14 | PG13 | PG12 | !PG15 |
| Y | TMC2209 | PE3 | PE2 | !PE1 | !PE4 |
| Y1 | TMC2209 | PB5 | PB4 | PB3 | !PB6 |
| Z | TMC2209 | PG10 | PG9 | !PD7 | !PG11 |
| Z1 | TMC2209 | PD5 | PD4 | !PD3 | !PD6 |
| Z2 | TMC2209 | PC6 | PC7 | !PC8 | !PD2 |
| E (T0) | TMC2240 | PC13 | PB3 | PB4 | !PC14 |

E pins are on Orbitool T0, all others on Manta. All UART addresses are
zero on independent buses. All 32 pins must be distinct and explicitly
owned only by their expected driver/stepper sections. Note that TMC2209
IOIN is register 0x06 (version 0x21), whereas TMC2240 IOIN is 0x04
(version 0x40); register maps are verified against pinned Kalico sources.
The native UART read and CRC parsing are exercised with completely
synthetic replies and independently encoded frames. The fake transport
rejects arbitrary frames and register writes. The simulated IFCNT stays
unchanged and corrupted replies must fail after five attempts. No
physical driver identity, fault status, supply or currents are validated.

For the next phase (8D2), the physical driver read-only test must not
start before the connected motor/heater outputs are physically isolated
and the owner confirms the independently protected supply. Do not
connect or disconnect motor plugs under power. Native MCU configuration
changes may reset devices and reapply firmware-defined initial pins.
No operational RatOS configuration is generated.

## CM5 execution (offline only)

```bash
cd ~/RatOS-Kalico-phase7h
/home/pi/klippy-env/bin/python phase8d1/review_drivers.py \
  ~/ratos-phase7i-review-jkst99fv \
  ~/ratos-phase7j-preflight-zgbtzt0_/phase7j-preflight.json \
  ~/ratos-phase8a-review-6hzir5xd/phase8a-audit.json \
  ~/ratos-8b-r037d4tn/phase8b-audit.json \
  ~/ratos-8c2-fan-zxy3gvqu/phase8c2-audit.json \
  ~/ratos-8c3-filament-xvpf4k8e/phase8c3-audit.json
```

Return the result and report path. No image build or Actions workflow.
