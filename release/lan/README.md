# Phase 11: direct Mainsail Configurator menu

Both image profiles install a Mainsail-native custom navigation entry in
`printer_data/config/.theme/navi.json`. Click **Configurator** to open the
wizard in the same tab, using the current hostname/IP rather than a fixed
address. The wizard is served through the existing HTTP Mainsail site:

- `http://ratos-kalico.local/configure/wizard` (V-Core identity)
- `http://ratos-voron.local/configure/wizard` (Voron identity)
- `http://<printer-ip>/configure/wizard`

There is no browser login, password, HTTPS certificate, port 8443 or SSH
forwarding. All available Configurator actions, including firmware and
Save & Apply, use the same local interface. Anyone on the permitted LAN
can access them. Use a trusted private network; never expose or port-forward
Mainsail or the Configurator to the internet. This HTTP mode is unencrypted.
The normal hardware-specific firmware checks, cold qualification and explicit
operator confirmation remain in effect; they are not browser authentication.

On a fresh card, `ratos-kalico-lan.service` waits for the private LAN and
existing loopback wizard, then provisions the same-origin route. Until then,
requests to the wizard return HTTP 503 rather than opening an unprovisioned
proxy. The service checks that the unauthenticated wizard returns HTTP 200
and that unexpected cross-origin POSTs and Host headers are rejected.

If boot cannot choose one private address or the host name/IP changes,
inspect the service and run the installer with the actual address:

    systemctl status ratos-kalico-lan.service
    sudo journalctl -u ratos-kalico-lan.service -b --no-pager
    sudo bash /usr/local/share/ratos-kalico-release/release/lan/install.sh --automatic 192.168.1.123

If the direct HTTP route is already installed, use `--refresh` instead of
`--automatic` to update the selected host/subnet. The previous route is backed
up under `/root/ratos-lan-backup.*`. The new installer does not migrate the
older authenticated HTTPS layout in place; use the matching older release or
install the new image. This does not start Klipper, flash firmware or alter
hardware qualification.

The image build checks nginx syntax offline. Actual first-boot browser and
hardware operation tests on the new image remain required. If the navigation
link was hidden in an existing Mainsail database, Interface Settings >
Navigation can re-enable it.
