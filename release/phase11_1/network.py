#!/usr/bin/env python3
"""Scoped NetworkManager broker. No printer, firmware, or shell operations."""
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import urllib.request
import uuid

NM = 'org.freedesktop.NetworkManager'
STATE = Path('/run/ratos-kalico-network/pending.json')
LAN = '/usr/local/share/ratos-kalico-release/release/lan/install.sh'
PRIVATE = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))

def run(*args, timeout=30):
    return subprocess.check_output(args, text=True, timeout=timeout, stderr=subprocess.DEVNULL,
                                   env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LC_ALL':'C'}).strip()

def fields(line):
    out, current, escaped = [], '', False
    for ch in line:
        if escaped:
            current += ch; escaped = False
        elif ch == '\\': escaped = True
        elif ch == ':':
            out.append(current); current = ''
        else: current += ch
    out.append(current)
    return out

def devices():
    items = []
    for line in run('nmcli','-t','-f','DEVICE,TYPE,STATE,CONNECTION','device','status').splitlines():
        d, typ, state, conn = fields(line)
        if typ in ('ethernet','wifi') and re.fullmatch(r'[A-Za-z0-9_.-]{1,15}',d):
            items.append(dict(device=d,type=typ,state=state,connection=conn))
    return items

def addresses():
    return [{'device':x['ifname'],'address':a['local']+'/'+str(a['prefixlen'])}
            for x in json.loads(run('ip','-j','-4','addr','show','scope','global'))
            for a in x.get('addr_info',[]) if a['family']=='inet']

def db_get(key):
    try:
        with urllib.request.urlopen('http://127.0.0.1:7125/server/database/item?namespace=mainsail&key='+key,timeout=3) as r:
            return json.load(r)['result']['value']
    except Exception: return ''

def db_set(key, value):
    req=urllib.request.Request('http://127.0.0.1:7125/server/database/item',
        data=json.dumps(dict(namespace='mainsail',key=key,value=value)).encode(),
        headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=5) as r:
        if 'result' not in json.load(r): raise ValueError('Mainsail database write failed')

def idle():
    if run('systemctl','is-active','klipper.service',timeout=5) != 'active':
        return
    with urllib.request.urlopen('http://127.0.0.1:7125/printer/objects/query?print_stats&extruder&heater_bed',timeout=5) as r:
        s=json.load(r)['result']['status']
    if s.get('print_stats',{}).get('state') in ('printing','paused') or any(
        float(s.get(h,{}).get('target',0)) != 0 for h in ('extruder','heater_bed')):
        raise ValueError('Finish the print and switch heaters off before changing the network.')

def scan(dev):
    rows = run('nmcli','-t','-f','SSID,SIGNAL,SECURITY','device','wifi','list','ifname',dev,'--rescan','yes',timeout=25)
    found={}
    for line in rows.splitlines():
        ssid, signal, security=fields(line)
        if ssid and signal.isdigit() and (ssid not in found or int(signal)>found[ssid]['signal']):
            found[ssid]=dict(ssid=ssid,signal=int(signal),security=security)
    return sorted(found.values(),key=lambda x:-x['signal'])

def checked_device(name, typ):
    if not any(d['device']==name and d['type']==typ for d in devices()): raise ValueError('Network interface unavailable')
    return name

def ipv4_config(data):
    method=data.get('method')
    if method=='auto': return {'method':'auto'}
    if method!='manual': raise ValueError('Select DHCP or static IPv4')
    addr=ipaddress.IPv4Interface(data['address'])
    gw=ipaddress.IPv4Address(data['gateway'])
    if not any(addr.network.subnet_of(n) for n in PRIVATE) or gw not in addr.network or gw==addr.ip or addr.network.prefixlen>30 or addr.ip in (addr.network.network_address,addr.network.broadcast_address) or gw in (addr.network.network_address,addr.network.broadcast_address):
        raise ValueError('Use a valid private LAN address/prefix and gateway')
    dns=[str(ipaddress.IPv4Address(x.strip())) for x in data.get('dns','').split(',') if x.strip()]
    return {'method':'manual','address':str(addr),'gateway':str(gw),'dns':dns}

def wifi_config(data):
    ssid=data.get('ssid',''); password=data.get('password',''); security=data.get('security','')
    if not isinstance(ssid,str) or not 1<=len(ssid.encode())<=32 or any(ord(x)<32 for x in ssid):
        raise ValueError('Invalid SSID')
    if security in ('','--'):
        if password: raise ValueError('Open Wi-Fi does not require a password')
        key=None
    elif '802.1X' in security or 'WEP' in security or not ('WPA' in security):
        raise ValueError('Only open and WPA2/WPA3 personal networks are supported')
    else:
        key='sae' if 'WPA3' in security and 'WPA2' not in security else 'wpa-psk'
        if not isinstance(password,str) or not (8<=len(password.encode())<=63 or key=='wpa-psk' and re.fullmatch('[a-fA-F0-9]{64}',password)) or any(ord(x)<32 for x in password):
            raise ValueError('Invalid WPA password')
    return ssid,password,key

def nm():
    import dbus
    bus=dbus.SystemBus()
    root=dbus.Interface(bus.get_object(NM,'/org/freedesktop/NetworkManager'),NM)
    return dbus,bus,root

def refresh():
    mode='--refresh' if Path('/etc/nginx/conf.d/ratos-kalico-lan.conf').exists() else '--automatic'
    run('/bin/bash',LAN,mode,timeout=60)

def pending():
    if not STATE.exists(): return None
    d=json.loads(STATE.read_text())
    if d['expires']<=time.time():
        STATE.unlink(missing_ok=True); return None
    return d

def start(data, typ):
    name=checked_device(data.get('device'),typ)
    if typ=='wifi': ssid,pwd,key=wifi_config(data)
    else: ipv4=ipv4_config(data)
    if pending(): raise ValueError('Confirm or cancel the pending network change first')
    dbus,bus,root=nm()
    device=root.GetDeviceByIpIface(name)
    cp=str(root.CheckpointCreate(dbus.Array([device],signature='o'),dbus.UInt32(150),dbus.UInt32(2)))
    expires=time.time()+145
    profile=str(uuid.uuid4())
    try:
        settings={'connection':{'id':'RatOS-Kalico '+name+' '+profile[:8],'uuid':profile,
                 'type':'802-11-wireless' if typ=='wifi' else '802-3-ethernet',
                 'interface-name':name,'autoconnect':dbus.Boolean(True),'autoconnect-priority':dbus.Int32(20)},
                  'ipv4':{'method':'auto'},'ipv6':{'method':'auto'}}
        if typ=='wifi':
            settings['802-11-wireless']={'ssid':dbus.ByteArray(ssid.encode()),'mode':'infrastructure'}
            if key: settings['802-11-wireless-security']={'key-mgmt':key,'psk':pwd}
        else:
            settings['802-3-ethernet']={}
            if ipv4['method']=='manual':
                addr=ipaddress.IPv4Interface(ipv4['address'])
                settings['ipv4']={'method':'manual','address-data':dbus.Array([dbus.Dictionary(
                    {'address':str(addr.ip),'prefix':dbus.UInt32(addr.network.prefixlen)},signature='sv')],signature='a{sv}'),
                    'gateway':ipv4['gateway'],'dns':dbus.Array([dbus.UInt32(int.from_bytes(socket.inet_aton(v),sys.byteorder)) for v in ipv4['dns']],signature='u')}
        # D-Bus transports the PSK; no secret in argv, stdout or application logs.
        settings=dbus.Dictionary({k:dbus.Dictionary(v,signature='sv') for k,v in settings.items()},signature='sa{sv}')
        _,active=root.AddAndActivateConnection(settings,device,dbus.ObjectPath('/'),timeout=20)
        prop=dbus.Interface(bus.get_object(NM,active),'org.freedesktop.DBus.Properties')
        for _ in range(35):
            state=int(prop.Get(NM+'.Connection.Active','State'))
            if state==2: break
            if state>=3: raise ValueError('Network activation failed')
            time.sleep(1)
        else: raise ValueError('Network activation timed out')
        ips=addresses()
        if not any(a['device']==name and any(ipaddress.ip_interface(a['address']).network.subnet_of(n) for n in PRIVATE) for a in ips):
            raise ValueError('No private IPv4 address received')
        d={'checkpoint':cp,'expires':expires,'profile':profile,'device':name}
        STATE.write_text(json.dumps(d))
        refresh()
        return {'pending':True,'addresses':ips}
    except Exception:
        try: root.CheckpointRollback(dbus.ObjectPath(cp))
        finally:
            STATE.unlink(missing_ok=True)
            try: refresh()
            except Exception: pass
        raise ValueError('Network change failed; previous connection restored')

def apply_identity(data):
    host=data.get('hostname',''); name=data.get('name','')
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',host) or not isinstance(name,str) or not 1<=len(name)<=80 or any(ord(c)<32 for c in name):
        raise ValueError('Enter a valid hostname and printer name')
    old=socket.gethostname(); hosts=Path('/etc/hosts'); before=hosts.read_text(); oldname=db_get('general.printername')
    try:
        db_set('general.printername',name)
        run('hostnamectl','set-hostname',host)
        lines=[l for l in before.splitlines() if not re.match(r'^\s*127\.0\.1\.1(?:\s|$)',l)]
        hosts.write_text('\n'.join(lines+['127.0.1.1\t'+host])+'\n')
        refresh()
    except Exception:
        run('hostnamectl','set-hostname',old); hosts.write_text(before)
        if oldname: db_set('general.printername',oldname)
        refresh(); raise ValueError('Identity change failed; previous identity restored')
    return {'hostname':host,'name':name}

def dispatch(data):
    action=data.get('action')
    if action=='status':
        p=pending()
        return {'devices':devices(),'addresses':addresses(),'hostname':socket.gethostname(),
                'name':db_get('general.printername'),'pending':bool(p),'expires':p['expires'] if p else None}
    if action=='scan': return {'networks':scan(checked_device(data.get('device'),'wifi'))}
    if action not in ('wifi','ethernet','identity','confirm','cancel'): raise ValueError('Unknown network operation')
    if action in ('confirm','cancel'):
        p=pending()
        if not p: raise ValueError('No pending network change')
        dbus,_,root=nm()
        getattr(root,'CheckpointDestroy' if action=='confirm' else 'CheckpointRollback')(dbus.ObjectPath(p['checkpoint']))
        STATE.unlink(missing_ok=True); refresh(); return {'pending':False}
    # A stopped Klipper service is allowed during first installation.
    active=subprocess.run(['systemctl','is-active','--quiet','klipper.service'],timeout=5).returncode==0
    if active: idle()
    if action=='identity': return apply_identity(data)
    return start(data,action)

if __name__=='__main__':
    os.umask(0o077)
    try:
        raw=sys.stdin.buffer.readline(16385)
        if len(raw)>16384: raise ValueError('Request too large')
        data=json.loads(raw)
        if not isinstance(data,dict): raise ValueError('Invalid request')
        result={'ok':True,**dispatch(data)}
    except ValueError as exc:
        # Never echo supplied credentials or raw subprocess errors.
        result={'ok':False,'message':str(exc) if type(exc) is ValueError else 'Invalid network settings'}
    except Exception:
        result={'ok':False,'message':'Network service unavailable or operation failed'}
    print(json.dumps(result),flush=True)
