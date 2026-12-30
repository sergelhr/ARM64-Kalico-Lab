#!/usr/bin/env python3
"""Resolve a private IPv4 LAN and a strict mDNS host label."""
import ipaddress
import json
import re
import socket
import subprocess
import sys

PRIVATE = tuple(ipaddress.IPv4Network(x) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))

def select(host, interfaces, requested=None):
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', host):
        raise ValueError('Invalid local hostname')
    candidates = set()
    for dev in interfaces:
        if 'UP' not in dev.get('flags', []):
            continue
        for item in dev.get('addr_info', []):
            if item.get('family') != 'inet' or item.get('scope') != 'global':
                continue
            iface = ipaddress.IPv4Interface(f"{item['local']}/{item['prefixlen']}")
            if any(iface.network.subnet_of(net) for net in PRIVATE):
                candidates.add(iface)
    if requested:
        address = ipaddress.IPv4Address(requested)
        candidates = {c for c in candidates if c.ip == address}
    if len(candidates) != 1:
        raise ValueError('Select exactly one active private LAN IPv4 address: sudo bash release/lan/install.sh IP')
    choice = candidates.pop()
    return str(choice.ip), str(choice.network), host + '.local'

def select_all(host, interfaces, requested=None):
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', host):
        raise ValueError('Invalid local hostname')
    candidates=set()
    for dev in interfaces:
        if 'UP' not in dev.get('flags',[]) or not re.match(r'^(?:eth|en|wlan|wl)[A-Za-z0-9_.-]*$', dev.get('ifname','')):
            continue
        for item in dev.get('addr_info',[]):
            if item.get('family')!='inet' or item.get('scope')!='global': continue
            iface=ipaddress.IPv4Interface(f"{item['local']}/{item['prefixlen']}")
            if any(iface.network.subnet_of(net) for net in PRIVATE): candidates.add(iface)
    if requested and not any(str(c.ip)==requested for c in candidates):
        raise ValueError('Requested address is not present')
    if not candidates: raise ValueError('No private LAN IPv4 address')
    return host+'.local', sorted((str(c.ip),str(c.network)) for c in candidates)

if __name__ == '__main__':
    try:
        args=json.loads(subprocess.check_output(['ip','-j','-4','addr','show','scope','global']))
        host=socket.gethostname().split('.')[0].lower()
        if len(sys.argv)>1 and sys.argv[1]=='--all':
            mdns, entries=select_all(host,args,sys.argv[2] or None if len(sys.argv)>2 else None)
            print(mdns)
            for address, network in entries: print(address,network)
        else:
            print(*select(host,args,sys.argv[1] or None if len(sys.argv)>1 else None), sep='\n')
    except (ValueError, KeyError) as exc:
        sys.exit(str(exc))
