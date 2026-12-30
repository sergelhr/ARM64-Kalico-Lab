# RatOS-Kalico — Phase 2: Configurator preview

**Experimental; not a printing release.** Builds on the validated Phase 1 Kalico
host image. Phase 2 preserves the actual upstream Next.js Configurator UI,
wizard, definitions and config-diff generator, but deliberately does not enable
operational commissioning yet.

## Source and integration

- MainsailOS 3.0.2 (Trixie ARM64) and the original Phase 1 Kalico pin are unchanged.
- Configurator source: [Rat-OS/RatOS-configurator](https://github.com/Rat-OS/RatOS-configurator/tree/9a820c035a4f112a5c78087ab343b5523be62831),
  commit `9a820c035a4f112a5c78087ab343b5523be62831`, on upstream v2.1.x.
  Clone from public upstream rather than requiring credentials to a private repo.
- Build the source on the ARM64 Trixie image with Debian Node.js/npm and pnpm
  9.14.2 using the upstream frozen dependency lockfile. Record Node version
  in `/etc/ratos-kalico-build`; apt packages and the CustoPiZer container tag
  remain unpinned, so this is not fully reproducible.
- Use `/home/pi/ratos-configurator/src` and preserve the upstream license.
  No upstream installer, git hooks, sudoers changes, CLI or Doctor installation.
- Replace Configurator startup instrumentation with a preview-only initialization.
  No automatic extension registration, config regeneration or service restarts.
- No upstream Moonraker config import or Configurator update-manager entry.
  The original Kalico remote and SHA must survive unchanged.
- Use a separate config/data/log tree under `/var/lib/ratos-kalico-preview`.
  Live printer configuration remains uninitialized. A symlink to the source
  definitions is only in the preview directory.
- Retain the actual wizard, skip RatOS Wi-Fi provisioning (MainsailOS owns
  networking), and display an explicit preview banner. Use a system sans serif
  instead of downloading Google Fonts during the image build.
- The tRPC server uses an explicit allowlist of reviewed read-only procedures,
  plus the configuration diff preview (temporary files only) and client logging.
  Saving, flashing, Wi-Fi changes, extension linking, reboot and restart
  operations are denied; this includes the upstream `kill` query.
- Keep the service on loopback only, with no nginx route and no public exposure.
  Systemd limits privilege elevation, devices, write paths, and network addresses.
  The old upstream Next.js version has not yet been security-upgraded or audited;
  loopback and SSH are required. This is not a hardened production service.

## Required validation

`bash phase2/validate.sh --upstream` checks the Phase 1 tests, phase2 shell
syntax, pins and preview tests. CI fetches the exact upstream source, applies
the patches, checks the diff, and verifies both target model sizes.

A full image build on `kalico/build-phase-2` builds the actual application
and starts it temporarily in the disposable chroot on 127.0.0.1:3038. The smoke
test checks the wizard route, the printer-list API and denial of the kill
and reboot procedures, then stops the temporary app. The image job refuses
to publish if the smoke test fails. This is not a browser interaction, a
complete security test, a printer config validation, or a Raspberry Pi boot test.

## Boot and access

Use spare media, keep the image's `pi` account (this integration uses fixed
paths), and leave motors, heaters and MCU/toolboard communication disconnected.
The expected result is an unconfigured Kalico instance with a preview UI.

After first boot, use your Pi's hostname/address:
```bash
ssh -N -L 3000:127.0.0.1:3000 pi@PRINTER_IP
```
Open http://127.0.0.1:3000/configure/wizard in your browser. Do not expose
port 3000 or add a reverse proxy yet. Mainsail remains separately accessible
through its original address. Live Moonraker-dependent screens may be incomplete
because the preview is deliberately isolated. The wizard may not advance
through MCU preparation or final save; those features remain disabled.

Check:
```bash
systemctl status ratos-configurator
journalctl -u ratos-configurator -b --no-pager
cat /etc/ratos-kalico-build
git -C ~/klipper remote -v
git -C ~/klipper rev-parse HEAD
```

If the experimental service fails, stop and disable only it:
```bash
sudo systemctl disable --now ratos-configurator
```
Phase 1 remains separately available. Do not run upstream RatOS Doctor,
installer, firmware migration, or Configurator update until ported.

## Target printers and subsequent gates

| Upstream definition | Selected size | Status |
| --- | --- | --- |
| Voron Design V2.4 (`voron-v24`) | 350 | Catalog only |
| Rat Rig V-Core 3.2H (`v-core-3-hybrid`) | 400 | Catalog only |

Phase 3: audit RatOS-specific Python extras, macros, G-code processor, hybrid
kinematics, firmware origin/branch checks, Moonraker extensions and update/Doctor
scripts; test config generation on both exact hardware inventories before
allowing saves or MCU programming. No heater, probe, endstop or other safety
checks may be bypassed. Native MCU firmware and real motion/thermal acceptance
belong to later printer-specific phases. KlipperScreen and Beacon are not
included in this preview.

The image workflow is manual-by-build-branch, with 120-minute timeout and a
five-day artifact retention period. Publishing or launching a full image
build can incur Actions minutes and artifact storage on the private repository.
