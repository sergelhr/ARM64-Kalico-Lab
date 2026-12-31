#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only inventory for planning ARM64 Kalico Lab OTA. No installer."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys


def command(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True,
                          timeout=10).stdout.strip()


def capacity(path):
    stat = os.statvfs(path)
    unit = stat.f_frsize
    return {"total_bytes": stat.f_blocks * unit,
            "used_bytes": (stat.f_blocks - stat.f_bfree) * unit,
            "available_bytes": stat.f_bavail * unit}


def read_text(path):
    try:
        return Path(path).read_bytes().rstrip(b"\0\n").decode("utf-8")
    except (OSError, UnicodeError):
        return None


def read_u32(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return int.from_bytes(data, "big") if len(data) == 4 else None


def boot_order(raw):
    values = re.findall(r"^BOOT_ORDER=(0x[0-9a-fA-F]+)$", raw, re.MULTILINE)
    return values[0] if len(values) == 1 else None


def manifest_revision(raw):
    values = re.findall(r"^RELEASE_REVISION=([A-Za-z0-9._-]{1,100})$", raw,
                        re.MULTILINE)
    return values[0] if len(values) == 1 else None


def topology(devices, root_id, boot_id):
    """Report only the boot/root disk; reject complex/non-direct layouts."""
    matches = []
    for disk in devices:
        if disk.get("type") != "disk":
            continue
        parts = [p for p in disk.get("children", []) if p.get("type") == "part"]
        if any(p.get("maj:min") == root_id for p in parts):
            matches.append((disk, parts))
    if len(matches) != 1:
        return {"layout": "unsupported-or-ambiguous", "disk": None,
                "partitions": [], "root": None, "boot": None}

    disk, parts = matches[0]
    root = [p for p in parts if p.get("maj:min") == root_id]
    boot = [p for p in parts if p.get("maj:min") == boot_id]
    def public(p):
        return {"device": p.get("name"), "size_bytes": p.get("size"),
                "filesystem": p.get("fstype")}
    layout = "same-disk-direct-partitions"
    if len(root) != 1 or len(boot) != 1 or root_id == boot_id:
        layout = "unsupported-or-ambiguous"
    return {"layout": layout,
            "disk": {"device": disk.get("name"), "size_bytes": disk.get("size"),
                     "partition_table": disk.get("pttype")},
            "partitions": [public(p) for p in parts],
            "root": public(root[0]) if len(root) == 1 else None,
            "boot": public(boot[0]) if len(boot) == 1 else None}


def make_report():
    devices = json.loads(command("lsblk", "--json", "--bytes", "--output",
                                 "NAME,TYPE,SIZE,FSTYPE,PTTYPE,MAJ:MIN"))["blockdevices"]
    root_id = command("findmnt", "--noheadings", "--output", "MAJ:MIN",
                      "--mountpoint", "/")
    try:
        boot_id = command("findmnt", "--noheadings", "--output", "MAJ:MIN",
                          "--mountpoint", "/boot/firmware")
    except subprocess.CalledProcessError:
        boot_id = None
    report = topology(devices, root_id, boot_id)
    try:
        order = boot_order(command("rpi-eeprom-config"))
    except (OSError, subprocess.SubprocessError):
        order = None
    base = "/proc/device-tree/chosen/bootloader/"
    report.update({
        "model": read_text("/proc/device-tree/model"),
        "architecture": platform.machine(),
        "release_revision": manifest_revision(
            read_text("/etc/ratos-kalico-build") or ""),
        "root_filesystem_capacity": capacity("/"),
        "boot_filesystem_capacity": capacity("/boot/firmware") if boot_id else None,
        "boot_order": order,
        "bootloader_partition": read_u32(base + "partition"),
        "bootloader_tryboot": read_u32(base + "tryboot"),
        "status": "inventory-only",
        "ota_eligible": None,
        "changes_applied": False,
        "warning": "Free filesystem space is not unallocated disk space. "
                   "This report does not authorize repartitioning or an update."
    })
    return report


def main():
    try:
        report = make_report()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        # Do not expose subprocess stderr, device identifiers or environment.
        print(json.dumps({"status": "inventory-failed",
                          "error_type": type(exc).__name__,
                          "changes_applied": False}, indent=2))
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
