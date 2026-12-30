#!/usr/bin/env python3
"""Install the Mainsail-native Configurator link and its HTTP entrypoint."""
import argparse
import json
from pathlib import Path
import re

ENTRY = {"title": "Configurator", "href": "/configure", "target": "_self",
         "position": 95}
REDIRECT = """    # RatOS-Kalico Configurator: same-origin HTTP, no browser login.
    location = /configure {
        return 302 /configure/wizard;
    }
    location = /configure/ {
        return 302 /configure/wizard;
    }
    location ^~ /configure/ {
        include /etc/nginx/ratos-kalico-lan-route.conf;
    }

"""


def add_navigation(contents):
    entries = json.loads(contents)
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ValueError("Invalid Mainsail custom navigation")
    entries = [e for e in entries if e.get("title") != ENTRY["title"]]
    return json.dumps(entries + [ENTRY], indent=2) + "\n"


def add_redirect(contents):
    if REDIRECT in contents:
        return contents
    if re.search(r"(?m)^\s*location\s+[^\n{]*?/configure\b", contents):
        raise ValueError("Existing Configurator nginx route; review before changing")
    # Match the stock MainsailOS web root, not Moonraker or another site.
    roots = list(re.finditer(r"(?m)^\s*root\s+/home/pi/mainsail\s*;[^\n]*\n", contents))
    if len(roots) != 1:
        raise ValueError("Expected one stock MainsailOS web root")
    index = roots[0].end()
    return contents[:index] + "\n" + REDIRECT + contents[index:]


def install(site, theme):
    nav = theme / "navi.json"
    if nav.is_symlink() or (nav.exists() and not nav.is_file()):
        raise ValueError("Unexpected navigation path")
    # Parse both files before writing either of them.
    configured = add_redirect(site.read_text())
    navigation = add_navigation(nav.read_text() if nav.exists() else "[]")
    site.write_text(configured)
    nav.write_text(navigation)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("site", type=Path)
    p.add_argument("theme", type=Path)
    a = p.parse_args()
    install(a.site, a.theme)
