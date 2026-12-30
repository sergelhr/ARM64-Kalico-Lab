# Printer identity and welcome artwork (Phase 10C)

Fresh builds select `--printer vcore` or `--printer voron`. The two hostnames
are ratos-kalico.local and ratos-voron.local respectively. The actual validated
printer selection is still made in the wizard. Nothing in this overlay changes
motor, heater, relay, firmware or calibration settings.

Existing installations: run as pi over SSH, with the printer idle. The repair
below uses pinned public artwork, backs up the old files, changes only the
host name and one Mainsail database key, and requires no Kalico restart.

    bash release/identity/repair.sh vcore

For the Voron specify voron. With the new source available on the Pi, optionally
update the already provisioned Phase 11 direct HTTP route:

    sudo bash release/lan/install.sh --refresh 192.168.1.123

Use the actual IP; this updates the allowed local network and .local name,
and backs up the previous route. A fresh Phase 11 install omits --refresh.
Earlier HTTPS installations require their matching release installer.
Do not expose the port to the internet. This does not open the firmware broker.

Use Ctrl+F5 in the browser. The existing welcome message uses its original
URL; its image will load if the asset is served. If a browser cached a broken
image, the next welcome message will reload it. The informational Base image
string is read from /etc/ratos-release on subsequent messages.
