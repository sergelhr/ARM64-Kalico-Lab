# Phase 10D — Z-hop (V-Core / Voron shared homing code)

## Behavior

* Normal `G28`, `G28 X`, `G28 Y` and `G28 Z` remain the public homing commands.
* When Z is really referenced, the pre-homing hop raises to at least the
  configured `z_hop` (15 mm by default). It never lowers an already higher Z.
* When Z is not referenced, skip only the pre-hop and report that the operator
  must establish physical clearance before the first homing. There is no
  fabricated coordinate, forced movement, pseudo-homing or automatic jog.
  **This is not an automatic collision-avoidance procedure**: before a cold
  G28 the user must verify clear XY travel, adequate nozzle/bed separation,
  Z travel and a correctly configured probe. The unhomed axis has no known
  position from which the firmware could calculate a safe lift. Do not start
  a homing sweep if that physical clearance is absent.
* Phase 10E: if Z is unreferenced and a bed mesh is active, G28 clears only
  the active native transform before the pre-hop decision. No saved profile
  or Beacon model is deleted; reload the desired mesh after genuine homing.
  A referenced Z retains the existing mesh behavior.
* `_Z_HOP` delegates to the native RatOS wrapper. In G90 it raises machine Z
  to at least `z_hop`, in G91 it raises by `z_hop`. A zero hop is a no-op;
  nonfinite or out-of-range moves fail. G90/G91 are restored after G28 and
  the Beacon initial calibration, including errors. No G92, Z-offset, or
  extrusion state is restored from an old pre-homing snapshot.
* The existing Contact calibration macro body and Proximity `G28 Z` path,
  native Beacon probe selection, Z tilt and QGL are not rewritten. Existing
  calibrated model and PID/mesh storage are not changed by the image build.
* No auto home, `FORCE_MOVE`, new authorization UI or relay/MCU operation.
  Configured Klipper service is enabled at boot; the blank image does not
  start an unconfigured printer. Startup remains distinct from homing.

## Integration

`qualify.py` checks the same guarded Phase 7C source SHA before installing
`ratos_homing_phase10d.py` as `klippy/extras/ratos_homing.py` in the private
qualified runtime. `patch_homing_macros()` changes only the effective
`_Z_HOP` and the optional initial Beacon calibration wrapper. The pinned
source checkout stays intact. The approved runtime records the exact new
hash; old reports cannot authorize a different runtime. A new image starts
without an old machine approval or calibration. The shared macro patch is
probe-independent where no Beacon exists; the existing full hardware
qualifier still supports only the qualified V-Core 3.2H configuration.
Voron 2.4 export/identity remains available, its hardware Save & Apply
qualification is not implemented here.

## Tests

`bash release/validate.sh` (offline; no Docker, MCU or image compilation).
`python3 -m unittest discover -s release/full -p test_phase10d.py -v`.
The image validation also runs the test with `RATOS_CONFIG_SOURCE` pointing
at the pinned actual RatOS templates. Models test unknown-Z/known-Z, absolute
and relative modes, boundary and nonfinite values, native recursive dispatch,
error cleanup, optional Beacon calibration and unchanged HOME_Z routing.
Mock success is not physical validation or a guarantee of nozzle clearance.

After an approved build and first configuration, test attended at a cold
printer with an independent stop available, after confirming the actual
limits and clear travel. Verify `G28 X`, `G28 Y`, then the real Z homing
using a qualified probe/model (contact initial calibration if needed).
Verify the resulting position with `GET_POSITION` and that the native
homed-axes report is correct. Check a known-Z hop below and above 15 mm,
G90/G91 mode preservation and a G91 hop only with sufficient travel.
Afterward perform normal G28 and separately validate Z tilt or QGL.
Do not use a motion test on an unqualified machine.

## Rollback

The Phase 10C base commit is `e394eb1e443bad023fc0c63ab0a75871f88496e3`.
Keep the current SD/eMMC image or a verified image backup and complete
`printer_data/config` backup (including `printer.cfg`, Beacon model and
mesh, RatOS.cfg and ratos-variables.cfg) before deploying a new image.
If the new build fails, boot that previous image; do not combine runtime
code, approval metadata or generated macros from different revisions.
To rebuild Phase 10C, check out that immutable commit in a **new** worktree
and build from the original MainsailOS archive. Never overwrite the known-good
image or change MCU firmware simply to roll back this host-only patch.
