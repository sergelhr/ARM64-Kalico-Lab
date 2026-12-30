#!/usr/bin/env python3
"""Fixed per-image printer identity. No runtime network or firmware changes."""
import argparse
import json
from pathlib import Path
import re

PROFILES = {
    "vcore": {"hostname": "ratos-kalico", "printer_name": "V-Core 3.2H 400"},
    "voron": {"hostname": "ratos-voron", "printer_name": "Voron 2.4 350"},
}


def hosts_text(text, hostname):
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", hostname):
        raise ValueError("Invalid hostname")
    lines = text.splitlines()
    result = []
    replaced = False
    for line in lines:
        if re.match(r"^\s*127\.0\.1\.1(?:\s|$)", line):
            if not replaced:
                result.append("127.0.1.1\t" + hostname)
                replaced = True
        else:
            result.append(line)
    if not replaced:
        result.append("127.0.1.1\t" + hostname)
    return "\n".join(result) + "\n"


def install(profile, root, theme):
    identity = PROFILES[profile]
    hostname = identity["hostname"]
    etc = root / "etc"
    if not (etc / "hostname").is_file() or not (etc / "hosts").is_file():
        raise ValueError("Expected image hostname files")
    theme.mkdir(parents=True, exist_ok=True)
    target = theme / "default.json"
    if target.is_symlink() or target.exists():
        raise ValueError("Unexpected pre-existing Mainsail theme defaults")
    (etc / "hostname").write_text(hostname + "\n")
    (etc / "hosts").write_text(hosts_text((etc / "hosts").read_text(), hostname))
    cloud = etc / "cloud/cloud.cfg.d"
    if cloud.is_dir():
        (cloud / "99-ratos-kalico-identity.cfg").write_text("preserve_hostname: true\n")
    # Mainsail initializes the user namespace from this file on a fresh
    # installation. No old DB, dashboard layout or macro/preset imports.
    target.write_text(json.dumps({"general": {"printername": identity["printer_name"]}, "editor": {"klipperRestartMethod": "RESTART"}}, indent=2) + "\n")
    return identity


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile", choices=PROFILES)
    p.add_argument("root", type=Path)
    p.add_argument("theme", type=Path)
    args = p.parse_args()
    print(json.dumps(install(args.profile, args.root, args.theme)))
