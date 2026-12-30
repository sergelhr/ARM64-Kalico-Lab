# Phase 7J — Shared-supply relay and runtime preflight

Phase 7I passed the actual 66 reference checks and six explicit fan pin
ownership checks on the CM5, with only the seven reviewed fan options
changed. This is still a review-only candidate, not an operational printer.

## Power topology and safety boundary

Owner reports the CM5 is powered by the Manta M8P v2 and the power
controller is BIGTREETECH Relay V1.2. The manufacturer's Manta board
configuration identifies PD14 as PS-ON. The relay manual describes
processor-controlled shutdown and short-circuit protection.

References:
- [BIGTREETECH Manta M8P V2.0 official board config](https://github.com/bigtreetech/Manta-M8P/blob/master/V2.0/Firmware/generic-bigtreetech-manta-m8p-V2_0.cfg)
- [BIGTREETECH Relay V1.2 user manual](https://github.com/bigtreetech/BIGTREETECH-Relay-V1.2/blob/master/BIGTREETECH%20Relay%20V1.2/BIGTREETECH%20Relay%20V1.2/Relay%20V1.2-Operating%20Instruction.pdf)

The previous printer.cfg used PD14 and requested power-off before
asking Linux to shut down. Because the host shares the Manta supply,
that sequencing cannot be assumed safe. During DFU, unexpected relay
cutoff interrupted the session. The owner now reports alternative
relay firmware and temporary bypass wiring. Do not treat bypass as a
normal operating mode. No live printer config, heating, movement or relay
control while the normal protection and electrical wiring are unverified.
Mains-voltage wiring is a qualified-person task, with equipment isolated
from power. Preserve all original protections.

The exact alternative firmware version and its configured delay and fault
behavior are unknown; do not assume timing based on the factory manual or
another custom firmware. Do not flash the relay or change its protection
settings in this phase.

A future automatic power-off design must independently ensure the host
has safely halted and storage has finished writing before supply removal,
or use an independently validated host power arrangement. A fixed delay
alone is not proof of completed shutdown. Startup/recovery and emergency
behavior must be verified separately. PD14 is reviewed for explicit
configuration ownership only; it is not configured, reserved or driven.

## Target preflight (no device I/O, no rebuild)

Run on the CM5 with the actual Phase 7I review directory. Pass current
owner-reported relay firmware family and wiring state explicitly; neither
is accepted as physical verification. For the reported situation:

```bash
/home/pi/klippy-env/bin/python phase7j/preflight.py \
    ~/ratos-phase7i-review-jkst99fv \
    --relay-firmware alternative --relay-wiring bypassed
```

The preflight rechecks the input/output hashes from the actual Phase 7I
review, reconstructs the candidate from the Phase 7H original, verifies
historical Phase 7G bench report scope, checks the current runtime
guards, re-parses the complete archived configuration and include hashes,
repeats the 66 reference and six explicit fan ownership checks, and
reports whether PD14 is already used by an explicit pin option.
The target output is a newly created private JSON report under the pi
home directory, not firmware, scripts or printer config. No automatic
power cut, hardware motion/heating or live runtime activation is
authorized by a successful preflight, even if the owner subsequently
reports normal relay wiring.

Provide the resulting phase7j-preflight.json and relay firmware repository
and exact version/configuration for the next design review. No GitHub
Actions, full image build or Configurator rebuild is necessary.
