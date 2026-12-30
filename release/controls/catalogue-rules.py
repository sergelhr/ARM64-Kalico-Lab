#!/usr/bin/env python3
"""Emit exact native USB aliases, no broad permissions or catch-all IDs."""
from catalogue import PROFILES, LEGACY
print("# Generated exact RatOS serial aliases; no permissions changed.")
for bid,p in PROFILES.items():
    if not p["native_usb"] or bid in LEGACY: continue
    print(f'SUBSYSTEM=="tty", KERNEL=="ttyACM*", ENV{{ID_BUS}}=="usb", ENV{{ID_SERIAL}}=="Klipper_{p["mcu"]}_{bid}", ENV{{ID_VENDOR_ID}}=="{p["vid"]}", ENV{{ID_MODEL_ID}}=="{p["pid"]}", ENV{{ID_USB_INTERFACE_NUM}}=="00", SYMLINK+="RatOS/{bid}"')
