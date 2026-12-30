# Phase 11.1 — private ARM64 development candidate

This release retains the pinned Kalico and MCU firmware versions from Phase 11,
including the Manta PD14 startup profile. It does not need a board reflash
solely for the host restart changes. Physical qualification is still limited
to the observed V-Core 3.2H configuration, and the new network and restart
features require on-device validation.

## First boot and Configurator

1. Flash the verified ARM64 image. Ethernet DHCP is the recommended first
   test. Open `http://ratos-kalico.local/configure/wizard`, the chosen Voron
   name, or the Pi's current IPv4 address. No browser login, TLS or SSH tunnel.
2. The first wizard screen always displays **Network connectivity**.
   It uses NetworkManager to list actual interfaces and scan for access points.
   WPA2/WPA3 Personal and open networks are supported; enterprise/hidden
   networks and captive portals are not qualified in this candidate.
3. For an unconfigured Pi without a private LAN address, the new first-boot
   service attempts to create a temporary `RatOS` setup hotspot at
   `192.168.50.1` with the standard RatOS WPA password `raspberry`.
   These are public setup credentials; use only for attended local setup.
   Join the network, then open `http://192.168.50.1/configure`.
   Hotspot and Wi-Fi client operation on the same adapter are not assumed
   to work simultaneously. The hotspot is not enabled on a configured printer.
4. Choose Ethernet DHCP/static IPv4 or Wi-Fi. NetworkManager checkpoints
   automatically roll back an unconfirmed change after 150 seconds.
   Reconnect using the new IP and click **Confirm network**; otherwise
   wait for rollback. Existing Ethernet remains connected when configuring Wi-Fi.
5. Set the hostname and display name separately, then continue to printer
   selection. The existing LAN-only origin rules are regenerated for all
   active private Ethernet/Wi-Fi addresses; DHCP renewal and rollback
   are covered by a timer. The hostname is announced through Avahi.
6. All saved configuration and firmware features retain the existing
   qualification boundary. No automatic homing or printing is added.

The official RatOS installation workflow is the reference:
https://os.ratrig.com/docs/installation/ . Unlike upstream 32-bit images,
RatOS-Kalico uses MainsailOS ARM64 and NetworkManager. Do not copy upstream
hotspot scripts directly. HTTP is not encrypted; use a trusted network
and never expose the Configurator to the Internet.

## Save & Restart / Beacon

The fresh Mainsail theme supplies `editor.klipperRestartMethod = RESTART`.
Existing Mainsail database preferences are not overwritten automatically.
Change the editor setting manually if restoring an old database.

The staged full-runtime patch sends Beacon's reset before the other MCU
reset handlers and waits for USB device nodes to stabilize (8–20 seconds)
after a firmware restart. It logs the retained configuration CRC without
changing the rejection condition. This is a candidate mitigation, not a
demonstrated hardware fix. If a board still reports a retained configuration
or a missing device, Kalico must remain in error; do not loop firmware restarts.

## On-device observations and follow-up corrections

- V-Core 3.2H CM5: waiting for the first active network link instead of
  all NetworkManager startup attempts reduced reported total boot time
  from 70.142 s to 12.845 s with Ethernet. The new image installs the
  15-second first-link wait override; Wi-Fi-only and hotspot boot still
  need physical validation. Remove
  `/etc/systemd/system/NetworkManager-wait-online.service.d/ratos-first-link.conf`
  and reload systemd to restore the previous wait policy.
- Existing Beacon calibration and extended Bed Mesh profiles were recovered
  after correcting the SAVE_CONFIG block format. Keep the RatOS mesh
  metadata and prefix all autosave lines correctly; do not strip the
  temperature or probe-method metadata. The user confirmed Heightmap works.
  Automated backup migration and persistence regression tests remain pending.

## Validation and rollback

- Back up `printer_data/config` and the working image before flashing.
- Test Ethernet DHCP, initial wizard, scan, Wi-Fi join, rollback on timeout,
  static IPv4 and hostname change. Verify both IP and .local access.
- Repeat an unchanged `RESTART`, Save & Restart with a comment-only change,
  and a supervised `FIRMWARE_RESTART` with the printer idle and outputs safe.
  Compare USB enumeration and Klippy logs; verify all required MCUs and
  sensors return ready. Do not interpret cold startup as print qualification.
- If the network UI fails, use local console or the unchanged Ethernet
  connection and NetworkManager tools. If the restart candidate fails,
  restore the previous image and configuration; retain the MCU firmware.
- To disable the new network setup, stop and disable
  `ratos-kalico-network.socket`, `ratos-kalico-hotspot.service` and
  `ratos-kalico-lan-refresh.timer`. Previous IP and profiles may be selected
  from NetworkManager. This does not start or reset the printer.

Build using the existing Windows 11 / Ubuntu VM guide, checking out branch
`kalico/phase-11.1`. No GitHub Actions build is needed.
