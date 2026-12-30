# Phase 6B — Beacon H and HDMI KlipperScreen host integration

Source-only preview. Hardware and ARM64 build are not validated yet.

Owner confirms HDMI touchscreen on CM5, and Beacon H. Beacon officially supports Kalico. The pinned upstream Beacon host commit 3ccd2e6ef943406d1819cf9aaeedeec1fe78030c is titled "Kalico ProbeList compatibility". Keep the official module; do not develop a replacement. Install it without calling its upstream installer, which also invokes a physical firmware update. Import-only validation and pip checks are required in the image build. No MCU or Beacon firmware flash.

**Hardware gate:** Beacon's own product page warns against direct connection to BTT Manta; use the recommended inline USB hub or a separate SBC before further testing. Existing USB enumeration is not evidence that the electrical connection is safe. Confirm final wiring, model, bed and offsets before probing.

KlipperScreen pinned to 2026-12-17 master commit c198419fc4ee55380e9a2c1c6b5011d83feed531. Use the upstream Wayland/Cage backend for HDMI on CM5 (KMS assumed; verify actual display and touch after boot). It connects to local Moonraker, no printer password or API key is embedded. The overlay renders the upstream unit and enables it offline. It deliberately omits upstream network migration, broad polkit permissions and reboot actions. Package and Python dependencies use the pinned upstream requirements files, which contain some ranges; they are not a complete transitive dependency lock. Target ARM64/Trixie dependency resolution and up-front import checks remain to be tested.

Update manager entries add Beacon and KlipperScreen with explicit dev channel and commit pins; also pin Moonraker at tested b559b9a81161f958a43c2f527b6ad96f73310d5d. Existing Kalico pin unchanged. If unexpected existing update policy or different Moonraker commit exists, fail rather than overwrite. No Beacon firmware-update install_script entry. Do not independently upgrade or recover via update manager during commissioning.

Phase 6A host fixes and read-only RatOS Configurator are retained. The candidate printer.cfg stays absent. RatOS extras runtime, MCU protocol, Beacon mounting, mechanical conversion and actual touchscreen operation remain unverified. No new image build has been launched.

References:
- https://www.beacon3d.com/product/beacon-h/
- https://docs.beacon3d.com/contact/
- https://github.com/beacon3d/beacon_klipper/tree/3ccd2e6ef943406d1819cf9aaeedeec1fe78030c
- https://klipperscreen.readthedocs.io/en/latest/Installation/
