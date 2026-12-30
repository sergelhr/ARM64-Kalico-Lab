# Phase 6A host fixes — follow-up validation

Owner reports no remaining VCIO errors after installing the udev rule and restarting Moonraker. The device was root:root mode 0600; pi was already a member of video. The targeted vcio rule (root:video, mode 0660) is now included in the Phase 6 offline overlay. No broad permission changes or live device triggering in the image chroot.

After time correction/restart, the owner logs show all five Git repositories passed validation (Moonraker, Kalico, mainsail-config, crowsnest, sonar); Mainsail web release lookup also passed. Kalico commit d13618c659f49b1a9235c80a5b16fc4cc6967952 is pinned, and its unofficial remote warning is expected. Moonraker is at b559b9a81161f958a43c2f527b6ad96f73310d5d, seven commits behind its remote and not update-manager pinned. Do not update the tested stack independently. Early TLS failure occurred before clock synchronization; boot-time synchronization policy still needs testing, not bypassing TLS.

## Next integration targets
- Beacon USB device enumerates; install and qualify the Beacon host extension at a reviewed commit with Kalico before enabling probe commands or calibration. Add a Moonraker update-manager entry with a compatible pin.
- KlipperScreen is not part of the current preview; review installation/dependencies and pinned Git revision, configure Moonraker connectivity and update-manager entry, test display independently of printer activation.
- Browser-based Configurator wizard remains to be tested. No active printer.cfg, MCU flash, motion or heating.
- New ARM64 image is not built by this source-only update. Use phase6/assemble-overlay.sh for future image build integration; phase6/validate-host-fixes.sh checks assembly, not physical hardware.

Reference: Raspberry Pi Linux vcio permission issue https://github.com/raspberrypi/linux/issues/4620
