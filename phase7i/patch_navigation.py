#!/usr/bin/env python3
"""Patch only the confirmed preview sidebar link to the owner's explicit LAN URL."""
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

REL = "src/app/sidebar-nav.tsx"
BEFORE = "c8d895a85e51b495d35c181e3bb5ffed2bef055716237649be13bce3babb4e45"


def validate_url(value):
    p = urlsplit(value)
    if p.scheme not in ("http","https") or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ("","/"):
        raise ValueError("Supply the local Mainsail origin, e.g. http://192.168.1.123/")
    # Only a plain local host/IP; no userinfo, trailing controls, or redirects.
    host = p.hostname
    try:
        addr = ipaddress.ip_address(host)
        valid = addr.is_private or addr.is_loopback
    except ValueError:
        valid = host == "localhost" or bool(re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.local",host))
    if not valid or (p.port is not None and not 1 <= p.port <= 65535) or any(c.isspace() for c in value):
        raise ValueError("Expected a LAN IP address, localhost or .local hostname")
    return p.scheme + "://" + p.netloc + "/"


def patch(root, url):
    url = validate_url(url)
    path = Path(root)/REL
    if not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=BEFORE:
        raise RuntimeError("Unexpected sidebar source; no changes written")
    source = path.read_text()
    old = "const mainsail = '/';"
    if source.count(old)!=1 or "href={mainsail}" not in source:
        raise RuntimeError("Unexpected sidebar link")
    path.write_text(source.replace(old, "const mainsail = " + json.dumps(url) + ";", 1))


if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1].startswith(("http://","https://")):
        print(validate_url(sys.argv[1]))
    elif len(sys.argv)==3:
        patch(sys.argv[1],sys.argv[2])
    else:
        raise SystemExit("Usage: patch_navigation.py CONFIGURATOR_ROOT LOCAL_MAINSAIL_URL")
