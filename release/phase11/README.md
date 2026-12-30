# RatOS-Kalico 0.1.0-beta.1 — private development preview

Phase 11 begins from the validated static Phase 10E source baseline. This is
not a public release or a claim that the new ARM64 image is print-qualified.
The repository stays private until the owner separately approves publication.
Project documentation, user-facing messages and new source comments are in English.

## Build and update status

- Current Kalico pin: `d13618c659f49b1a9235c80a5b16fc4cc6967952`.
- Upstream `main` was checked on 2026-12-29 and returned the same commit.
  There is no newer upstream commit to integrate at that observation.
- MainsailOS 3.0.2 ARM64, RatOS Configurator source/v2.1.3, Mainsail v2.20.0
  and Sonar v0.2.1 remain pinned as in Phase 10E.
- The image adds a read-only upstream comparison command. The Mainsail
  Update Manager entry still reports the actual connected Kalico version
  and remains image-managed. It does not activate or flash arbitrary upstream
  changes.
- A transactional, rollback-capable native update mechanism remains a
  development milestone, not an available feature in this initial preview.

## Configurator access

Fresh Phase 11 images open the complete Configurator directly at
`http://ratos-kalico.local/configure/wizard` (or the printer IP / Voron name).
No username, password, certificate approval, port 8443 or SSH tunnel is
required, including for available Save & Apply and firmware operations.
HTTP is not encrypted. All devices on the permitted private LAN can access
the wizard; do not expose it to the internet. Hardware checks and explicit
operator confirmations are unchanged. See [LAN setup](../lan/README.md).

## Local build

For a complete Windows 11 / Hyper-V / Ubuntu setup, see the [step-by-step Windows 11 VM image build guide](BUILD-WINDOWS-11.md).

Use the verified original MainsailOS archive on an Ubuntu build machine.
Keep the known-good 10E image, its configuration backup and MCU binaries.
Do not run two image builds in the same workspace. At least 35 GiB of free
space is required; 50 GiB is recommended. No GitHub Actions are required.

```bash
git fetch origin kalico/phase-11
git worktree add --detach ~/RatOS-Kalico-phase11 FETCH_HEAD
cd ~/RatOS-Kalico-phase11
bash release/build-local.sh --printer vcore \
  ~/RatOS-Kalico-builds/base/input.img.xz \
  ~/RatOS-Kalico-builds/phase11-$(date +%Y%m%d-%H%M%S)
```

The `--printer voron` option selects the Voron network/display identity;
it does not qualify the hardware. The current live activation qualifier
is still specific to the tested V-Core configuration. Other catalogue
selections can be exported and saved as candidates.

On completion, verify `sha256sum -c output.img.sha256` in the output directory.
The image manifest identifies this development build as `0.1.0-beta.1-dev`
and `private-preview`. On a newly imaged system, use the normal Configurator
menu and the attended, cold qualification workflow. Never transplant previous
activation approvals into a new image. Do not flash boards simply because a
host image changed; verify the exact dictionary and hardware profile.

## Checking for a new Kalico revision

On the build VM:

```bash
python3 release/phase11/check-update.py --manifest phase1/overlay/files/versions.env
```

On the new image, as an ordinary user:

```bash
ratos-kalico-check-update
```

This queries only the upstream Git reference. `matches` means the pinned
image commit and upstream reference are equal, not that every live file or MCU
is identical. `different-candidate-needs-review` means a different commit was
observed, not that it is newer or compatible. `unavailable` is a query failure.
No code installation, service restart or hardware operation is performed.

### Native update development checklist

1. Verify the upstream commit, ancestry, version and full diff from the
   known-good pin. Keep the candidate SHA immutable during qualification.
2. Rebase the RatOS integration patches; test actual native Python modules,
   Beacon Contact/Proximity, profile metadata, Z-hop, hybrid motion,
   SAVE_CONFIG layout, postprocessor and both printer profiles.
3. Recompile all firmware variants from that SHA, preserve the selected
   board-specific startup pin policy (including opt-in legacy PD14), and
   record host and MCU dictionary hashes. Beacon firmware is separate.
4. Design and test a release-artifact updater that stages immutable source
   and dependencies, preserves configuration and extensions, refuses unsafe
   activation, supports rollback after failed cold startup, and never
   auto-flashes or auto-homes the machine. Only approved releases become
   actionable in the Update Manager. The source-check command is step one.
5. Test rollback and power-loss boundaries on a spare image, then test cold
   startup and physical operation on both target printers with the owner.

## Publication checklist

- [Tested hardware and compatibility](TESTED-HARDWARE.md) is the initial
  evidence-based hardware document. Update it from real test results.
- Audit all Git refs and history for tokens, personal device identifiers,
  addresses, private configurations, logs and other sensitive material.
  The existing private repository is **not** yet approved for visibility change.
- Keep unique serial aliases, learned Beacon models, personal travel limits,
  PID coefficients and other user calibration outside distributed defaults.
  Verify the fresh-image overlay and generated configurations use discovered
  device identities instead of a prior owner's IDs.
- Make relay/UPS configuration an explicit hardware-specific option. The
  private image inherits the legacy Manta PD14 compiler profile; this must
  not be a universal public default.
- Preserve upstream license texts, copyright notices and attribution; review
  image redistribution obligations and bundled assets before publication.
- Add English installation, commissioning, migration and troubleshooting
  guides, contributor guidance, a changelog, and known limitations.
- Produce an independently verified ARM64 artifact and SHA-256; qualify actual
  printing and rollback on the V-Core and independently qualify the Voron.
- Obtain explicit owner approval before changing visibility or publishing a tag,
  release or image. Proposed public name: `v0.1.0-beta.1`.
