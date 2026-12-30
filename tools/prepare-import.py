#!/usr/bin/env python3
"""One-time, local-only preparation of the 11.2 source snapshot."""
from pathlib import Path
import ast
import re
import subprocess

root = Path.cwd()
url = subprocess.check_output(['git', 'remote', 'get-url', 'origin'], text=True).strip()
if url not in ('https://github.com/sergelhr/ARM64-Kalico-Lab.git', 'git@github.com:sergelhr/ARM64-Kalico-Lab.git'):
    raise SystemExit('Run only in the new lab checkout, never in the original repository')
if not (root/'release/full/qualify.py').is_file():
    raise SystemExit('Source snapshot not imported')
if (root/'.github/workflows').exists():
    raise SystemExit('Remove automatic workflows before importing')
changes = {}
def read(path):
    return changes.get(path, (root/path).read_text())
def change(path, old, new):
    text = read(path)
    if text.count(old) != 1:
        raise SystemExit(f'Expected exactly one source anchor in {path}')
    changes[path] = text.replace(old, new, 1)
def pattern(path, old, new):
    text = read(path)
    out, n = re.subn(old, lambda _: new, text)
    if n != 1:
        raise SystemExit(f'Expected exactly one pattern in {path}, got {n}')
    changes[path] = out

# A probe is selected only when exactly one by-id candidate exists and its
# resolved USB device reports the expected vendor, product and unique serial.
# Never open a serial port merely to discover identity.
p = 'phase7h/audit_candidate.py'
pattern(p, r'    "beacon": "/dev/serial/by-id/usb-Beacon_Beacon_RevH_[A-Za-z0-9]+-if00",', '    "beacon": "/dev/beacon",')
change(p, '    serials = {}\n    for section, expected in BY_ID.items():',
'''    serials = {}
    paths = dict(BY_ID)
    try:
        paths["beacon"] = beacon_path()
    except (OSError, ValueError):
        paths["beacon"] = None
    for section, expected in paths.items():''')
change(p, '        identity_ok = value in (expected, ALIASES[section])',
          '        identity_ok = expected is not None and value in (expected, ALIASES[section])')
change(p, 'def require(ok, msg):', '''def beacon_path(devroot=Path("/dev"), sysroot=Path("/sys")):
    matches = sorted((devroot / "serial/by-id").glob("usb-Beacon_Beacon_RevH_*-if00"))
    if len(matches) != 1 or not matches[0].is_symlink():
        raise ValueError("Exactly one Beacon Rev H USB device is required")
    link = matches[0]
    target = link.resolve(strict=True)
    if target.parent != devroot or not re.fullmatch(r"ttyACM\\d+", target.name) or not target.is_char_device():
        raise ValueError("Invalid Beacon serial device")
    node = (sysroot / "class/tty" / target.name / "device").resolve(strict=True)
    usb = next((p for p in (node, *node.parents)
                if (p / "idVendor").is_file() and (p / "idProduct").is_file()), None)
    if usb is None:
        raise ValueError("Beacon USB metadata missing")
    vendor, product, serial = [(usb / k).read_text().strip() for k in ("idVendor", "idProduct", "serial")]
    if (vendor.lower(), product.lower()) != ("04d8", "e72b") or not serial or link.name != f"usb-Beacon_Beacon_RevH_{serial}-if00":
        raise ValueError("Beacon USB identity mismatch")
    if link.resolve(strict=True) != target:
        raise ValueError("Beacon USB identity changed")
    return str(link)


def require(ok, msg):''')
change('release/full/qualify.py', "    for s,path in audit.BY_ID.items(): cfg.set(s,'serial',path)",
       "    for s,path in audit.BY_ID.items():\n        cfg.set(s,'serial',audit.beacon_path() if s=='beacon' else path)")
p = 'phase7g/files/protocol_review.py'
pattern(p, r'BEACON_ID = "usb-Beacon_Beacon_RevH_[A-Za-z0-9]+-if00"', 'BEACON_ID_PATTERN = "usb-Beacon_Beacon_RevH_*-if00"')
change(p, '        byid = pathroot / "serial/by-id" / BEACON_ID',
'''        matches = sorted((pathroot / "serial/by-id").glob(BEACON_ID_PATTERN))
        if len(matches) != 1:
            raise RuntimeError("Exactly one Beacon Rev H USB device is required")
        byid = matches[0]''')
change(p, '        if byid.resolve(strict=True) != target:',
'''        serial = metadata.get("serial", "")
        if ((metadata.get("idVendor", "").lower(), metadata.get("idProduct", "").lower())
                != ("04d8", "e72b") or not serial
                or byid.name != f"usb-Beacon_Beacon_RevH_{serial}-if00"):
            raise RuntimeError("Beacon USB identity mismatch")
        if byid.resolve(strict=True) != target:''')

# Legacy udev alias is a model alias only. The qualifier independently verifies
# that exactly one probe exists, and writes its exact discovered by-id path.
p = 'phase7i/overlay/files/99-ratos-kalico-beacon.rules'
pattern(p, r'ENV\{ID_SERIAL_SHORT\}=="[A-Za-z0-9]+"', 'ENV{ID_SERIAL_SHORT}=="?*"')
p = 'phase7i/beacon-alias.sh'
pattern(p, r'id=/dev/serial/by-id/usb-Beacon_Beacon_RevH_[A-Za-z0-9]+-if00',
'''shopt -s nullglob
ids=(/dev/serial/by-id/usb-Beacon_Beacon_RevH_*-if00)
[[ ${#ids[@]} == 1 ]] || { echo 'Exactly one Beacon Rev H USB device required' >&2; exit 1; }
id=${ids[0]}''')
pattern(p, r"grep -Fxq 'ID_SERIAL_SHORT=[A-Za-z0-9]+' <<<\"\$props\"",
'''serial=${id##*RevH_}
serial=${serial%-if00}
[[ -n "$serial" ]]
grep -Fxq "ID_SERIAL_SHORT=$serial" <<<"$props"''')
change('phase7i/overlay/79-beacon-alias', 'owner-revh-exact-identity-installed-not-probed', 'revh-model-alias-installed-not-probed')

# Clarify the harmless absence of a Kalico firmware definition for Beacon.
p = 'release/controls/generate-catalogue.py'
change(p, '        base=f"{RATOS_PIN}:configuration/boards/{name}/"\n        try:',
'''        if name == "beacon":
            # Vendor firmware: not a Kalico firmware compilation target.
            continue
        base=f"{RATOS_PIN}:configuration/boards/{name}/"
        try:''')

# Replace only the private project-specific documentation references and LAN
# examples. Keep upstream attribution and all actual build directories.
p = 'release/phase11/BUILD-WINDOWS-11.md'
t = read(p).replace('git clone --branch kalico/phase-11 --single-branch', 'git clone --branch main --single-branch')
t = t.replace('https://github.com/sergelhr/' + 'RatOS-' + 'Kalico.git', 'https://github.com/sergelhr/ARM64-Kalico-Lab.git').replace('~/RatOS-Kalico-phase11', '~/ARM64-Kalico-Lab').replace('git fetch origin kalico/phase-11', 'git fetch origin main').replace('current Phase 11 branch', 'main branch').replace('Obtain RatOS-Kalico source', 'Obtain ARM64 Kalico Lab source')
changes[p] = t
p = 'phase7i/README.md'
t = read(p).replace('the exact owner-specific Beacon udev rule', 'a Beacon Rev H model alias; qualification requires exactly one verified probe').replace("This example is the owner's present printer address; provide the actual", 'This is an example LAN address; provide the actual')
changes[p] = t

for folder in [*root.glob('phase*'), root/'release']:
    for path in folder.rglob('*'):
        if not path.is_file() or path.is_symlink() or '__pycache__' in path.parts:
            continue
        p = str(path.relative_to(root))
        try:
            t = read(p)
        except (UnicodeError, OSError):
            continue
        out = t.replace('.'.join(('192','168','1','40')), '192.168.1.123')
        if out != t:
            changes[p] = out

# Test discovery with synthetic USB metadata only; never use real devices.
changes["release/tests/test_lab_beacon.py"] = '''
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "phase7h"))
from audit_candidate import beacon_path


class LabBeacon(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.dev = base / "dev"
        self.sys = base / "sys"
        self.byid = self.dev / "serial/by-id"
        self.byid.mkdir(parents=True)
        self.target = self.dev / "ttyACM0"
        self.target.touch()
        self.node = self.sys / "class/tty/ttyACM0/device"
        self.node.mkdir(parents=True)
        for k, v in (("idVendor", "04d8"), ("idProduct", "e72b"), ("serial", "SYNTHETIC123")):
            (self.node / k).write_text(v)
        self.link = self.byid / "usb-Beacon_Beacon_RevH_SYNTHETIC123-if00"

    def test_missing_and_multiple_fail_closed(self):
        with self.assertRaises(ValueError):
            beacon_path(self.dev, self.sys)
        self.link.symlink_to(self.target)
        (self.byid / "usb-Beacon_Beacon_RevH_SECOND-if00").symlink_to(self.target)
        with self.assertRaises(ValueError):
            beacon_path(self.dev, self.sys)

    def test_unique_and_verified(self):
        self.link.symlink_to(self.target)
        with patch.object(Path, "is_char_device", return_value=True):
            self.assertEqual(beacon_path(self.dev, self.sys), str(self.link))
            (self.node / "idProduct").write_text("ffff")
            with self.assertRaises(ValueError):
                beacon_path(self.dev, self.sys)

    def test_regular_node_and_serial_mismatch_rejected(self):
        self.link.symlink_to(self.target)
        with self.assertRaises(ValueError):
            beacon_path(self.dev, self.sys)
        with patch.object(Path, "is_char_device", return_value=True):
            (self.node / "serial").write_text("OTHER")
            with self.assertRaises(ValueError):
                beacon_path(self.dev, self.sys)
'''

# Verify all planned Python edits parse before making changes.
for p, t in changes.items():
    if p.endswith('.py'):
        ast.parse(t, filename=p)
for p, t in changes.items():
    (root/p).write_text(t)
print(f'Updated {len(changes)} files; no hardware, Git commit, push or image build performed.')
