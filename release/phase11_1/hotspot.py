#!/usr/bin/env python3
"""Fresh unconfigured images only: temporary setup AP if no LAN is connected."""
from pathlib import Path
import ipaddress
import json
import subprocess
import sys
import time
import uuid
import dbus

NM='org.freedesktop.NetworkManager'
keyfile=Path('/var/lib/ratos-kalico-network/hotspot-password')
profilefile=keyfile.with_name('hotspot-profile')
if Path('/home/pi/printer_data/config/printer.cfg').exists():
    sys.exit(0)

def private_address():
    data=json.loads(subprocess.check_output(['ip','-j','-4','addr','show','scope','global']))
    return any(d['ifname'].startswith(('eth','en','wlan','wl')) and
        any(ipaddress.ip_address(a['local']).is_private for a in d.get('addr_info',[])) for d in data)

for _ in range(15):
    if private_address(): sys.exit(0)
    time.sleep(2)

bus=dbus.SystemBus()
root=dbus.Interface(bus.get_object(NM,'/org/freedesktop/NetworkManager'),NM)
wifi=[]
for dev in root.GetDevices():
    prop=dbus.Interface(bus.get_object(NM,dev),'org.freedesktop.DBus.Properties')
    if int(prop.Get(NM+'.Device','DeviceType'))==2 and bool(prop.Get(NM+'.Device','Managed')):
        wifi.append((dev,str(prop.Get(NM+'.Device','Interface'))))
if not wifi: sys.exit(0)
device,interface=wifi[0]
keyfile.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
password='raspberry'  # Standard RatOS first-boot setup password.
keyfile.write_text(password+'\n')
keyfile.chmod(0o600)
settings_obj=dbus.Interface(bus.get_object(NM,'/org/freedesktop/NetworkManager/Settings'),NM+'.Settings')
prior=None
profile=str(uuid.uuid4())
if profilefile.exists():
    try:
        candidate=profilefile.read_text().strip()
        prior_path=settings_obj.GetConnectionByUuid(candidate)
        existing=dbus.Interface(bus.get_object(NM,prior_path),NM+'.Settings.Connection')
        current=existing.GetSettings()
        if (str(current['connection']['id'])=='RatOS-Kalico setup'
                and str(current['802-11-wireless']['mode'])=='ap'):
            prior=existing
            profile=candidate
    except (dbus.DBusException, KeyError): pass
settings={'connection':{'id':'RatOS-Kalico setup','uuid':profile,'type':'802-11-wireless',
                       'interface-name':interface,'autoconnect':dbus.Boolean(False)},
          '802-11-wireless':{'mode':'ap','ssid':dbus.ByteArray(b'RatOS')},
          '802-11-wireless-security':{'key-mgmt':'wpa-psk','psk':password},
          'ipv4':{'method':'shared','address-data':dbus.Array([dbus.Dictionary(
              {'address':'192.168.50.1','prefix':dbus.UInt32(24)},signature='sv')],signature='a{sv}')},
          'ipv6':{'method':'disabled'}}
settings=dbus.Dictionary({k:dbus.Dictionary(v,signature='sv') for k,v in settings.items()},signature='sa{sv}')
if prior is not None:
    # Also migrate existing setup profiles, so legacy random passwords cannot persist.
    prior.Update(settings)
    root.ActivateConnection(prior_path,device,dbus.ObjectPath('/'),timeout=20)
else:
    root.AddAndActivateConnection(settings,device,dbus.ObjectPath('/'),timeout=20)
profilefile.write_text(profile+'\n')
print('Temporary RatOS setup AP requested at 192.168.50.1. Use the standard RatOS setup password.')
