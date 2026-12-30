# Full RatOS startup qualification (RatRig V-Core 3.2H 400)

## Phase 10D Z-hop

See [Phase 10D](PHASE10D.md) for mode-safe homing, test and rollback details.

## Phase 9C persistence and restart correction

The next consolidated image packages this directory and the required offline
review helper at `/usr/local/share/ratos-kalico-release`. The corrected
qualifier retains the pinned fastconfig source hash check, then changes only
the private copy to return a deep-copied, non-cached status during pre-connect
API queries. Once connected it still uses the original immutable snapshot.
The approved-runtime hash therefore changes; a new Save & Apply setup requires
fresh cold qualification rather than silently changing an approved runtime.

Save & Apply now splits the qualified effective configuration into generated
hardware/runtime defaults (`RatOS.cfg`) and personal overrides (`printer.cfg`).
It uses the original wizard printer.cfg to identify ownership, but uses only
already qualified effective values. Heater PID control/profile defaults,
known probe/endstop/shaper calibration fields and model/profile sections are
kept in the personal file. An effective baseline is retained in the private
approval directory and the actual native parser compares both layouts before
first activation. The image tests the real native SAVE_CONFIG flow twice
with `autosave_includes=False` and checks that RatOS.cfg never changes.

This is not a migration of a running printer or its existing saved calibrations.
Keep the current calibrated `printer.cfg` and backups. Never re-run first-time
Apply or flash a new image just to install these fixes on a working printer.
The existing controls, LAN setup and explicit cold qualification steps still
apply; the image does not auto-enable a full printer or authorize motion.

This is the next real full-config startup step, not a new disk image. The
current wizard's Save button already generates and persists a complete
selected bundle. The eight explicit preview loader errors still prevent
starting that bundle with the installed runtime. This utility takes the
latest saved configuration (or an explicit `review.json`), checks the 66
reference checks and exact source revisions, constructs a private copy of
Kalico with all eight audited RatOS constructors restored, retains their
compatibility fixes, compiles a pinned private Linux host MCU, and attempts
an actual full configuration startup. The part and hotend fan values use
the Phase 8C2 observed bench settings, including the 0.5 hotend duty limit
and 10 kHz converter PWM. Relay/UPS macros are not restored. The physical
heater/motor/relay outputs MUST be isolated (including during MCU reboot),
with independent protection and cooling. Do not reconnect anything live.

## Run on the CM5

1. In RatOS Configurator select the actual V-Core 3.2H hardware and use
   **Save configuration on Pi**. This utilises the real current wizard
   selection, not the historical fixture.
2. Transfer the `release/full` and `phase7h` source directories to the Pi
   from the project checkout. Stop the normal Kalico service. Check the
   power arrangement and physically isolate heaters/motors/relay control.
3. As user `pi`, from the checkout:

   ```bash
   sudo systemctl stop klipper
   /home/pi/klippy-env/bin/python release/full/qualify.py \
     --outputs-isolated --relay-isolated --stable-supply
   ```

   An optional positional filename selects an existing exported or saved
   JSON rather than the newest saved candidate. `--prepare-only` only
   parses/validates the configuration, prepares runtime and compiles the
   Linux host MCU; it performs no serial I/O.

The full startup runs a time-limited, sandboxed transient service as pi,
using a private host MCU, private virtual SD directory and private API
socket. It queries only startup state, object inventory, cold
extruder/bed readings, zero requested heater targets, unhomed axes and
firmware identity. No G-code requests are sent. The native process still
configures actual MCU pins and startup macros are executed; hence the
physical isolation prerequisite. The test stops both private processes
and the transient service on exit. The ordinary Klipper service remains
stopped, with original config and extras untouched. The test may leave
MCUs configured until the next reset. The report and logs remain under
`/home/pi/ratos-full-*/`. Send `full-startup-audit.json` and the end of
`klippy.log` if not Ready. Do not run homing or reconnect heater/motor
outputs merely because Ready is reported; actual commissioning remains
separate.

## Next: full Save & Apply

The full configuration and actual startup must pass first. Permanent
activation (transactional install, RatOS template/include and variable path
migration, host MCU service management, automatically restarting ordinary
Klippy, backup/rollback and wizard integration) is not implemented by this
qualifier. Operational postprocessing and physical homing/heating are still
unqualified. Do not enable all preview routes or copy this private flattened
configuration into the live config directory. The private configuration
uses temporary variables, MCU and G-code paths by design.

## Phase 9C/9D physical follow-up (existing commissioned selection)

The PID coefficients already verified after restart on the owner's existing
printer remain in its personal configuration; do not recalibrate just to
consume the new software. Verify stable regulation of each heater separately
at its previous calibration target, with the other heater and all motion off.
Only start heating once electrical ratings, independent protection and the
hotend fan (including shutdown behavior) are qualified, with an attended
operator and independent power-off. Record the settled temperature range and
power, then return target to zero and observe cooldown. A software status or
target of zero is not proof of electrical isolation. No heater commands are
sent by the image build or the native regression.

For Phase 9D first verify the three configured Z drivers using the read-only
`DUMP_TMC STEPPER=stepper_z`, `DUMP_TMC STEPPER=stepper_z1`, and
`DUMP_TMC STEPPER=stepper_z2` commands after both heaters have cooled and
been physically isolated. These do not test physical direction or motion.
Confirm the bed is mechanically supported and all three leadscrews have safe
clearance. The separate bounded synchronous Z commissioning profile is not
an in-place replacement for the existing full configuration. Do not run
single-motor forced travel on a mechanically coupled bed, use G28 or run Z-TILT
to determine direction. Actual small Z travel requires its own supervised
setup and qualification.

### Phase 9D: first supervised Z-only movement

Run `python3 release/full/phase9d_z.py --check` as pi while the full service is Ready and both heaters are cold, targets and power zero. It checks the three live pin aliases and driver/motion values against the installed hash-pinned Z profile. `--jog` repeats those checks, requires physical isolation/support and explicit attended confirmation, stops the normal service, starts a private Z-only Klippy, and permits exactly one +0.10 mm synchronized relative jog at 0.5 mm/s. No homing, heating or live config writes. Motors are disabled after the observation and the normal service remains stopped. Physical direction, travel and synchronization require operator observation; commanded positions are not encoder feedback. Do not use a different printer or modified profile.

If the toolboard disappears during the first private startup and the audit records a timeout with zero motion, use `phase9d_manta.py --check` with normal Klipper stopped. It reparses the current printer configuration using the pinned native parser and requires exact agreement with the previous live Z reference. `--jog` runs the same first relative jog with only the Manta and bed sensor. The hotend sensor is absent in this session: both heater loads must be electrically isolated and cold. The full config is unchanged; restore the USB hub separately before normal startup.

After a successful first Manta-only 0.10 mm command with all three motors disabled afterwards but physical motion not observed, use `phase9d_repeat.py --check` then `--jog`. This uses a private in-memory speed override (0.1 mm/s) without editing the installed module and allows three +0.15 mm jogs only, each separately confirmed, total 0.45 mm. Native solver displacement and computed step deltas are checked per motor (480 steps per jog). These are not encoder feedback; physical direction and motion still need visual confirmation.
