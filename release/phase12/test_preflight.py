# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import preflight


def part(name, device, filesystem):
    return {"name": name, "maj:min": device, "type": "part",
            "fstype": filesystem, "size": 100}


def fixture():
    return [
        {"name": "mmcblk0", "type": "disk", "size": 300, "pttype": "dos",
         "serial": "NOT_FOR_REPORT", "children": [
             part("mmcblk0p1", "179:1", "vfat"),
             part("mmcblk0p2", "179:2", "ext4")]},
        {"name": "sda", "type": "disk", "size": 100, "children": [
            part("sda1", "8:1", "ext4")]}
    ]


class Preflight(unittest.TestCase):
    def test_direct_sd(self):
        r = preflight.topology(fixture(), "179:2", "179:1")
        self.assertEqual(r["layout"], "same-disk-direct-partitions")
        self.assertEqual(r["disk"]["device"], "mmcblk0")
        self.assertEqual(len(r["partitions"]), 2)
        self.assertNotIn("sda", str(r))
        self.assertNotIn("NOT_FOR_REPORT", str(r))

    def test_boot_on_other_disk(self):
        self.assertEqual(preflight.topology(fixture(), "179:2", "8:1")["layout"],
                         "unsupported-or-ambiguous")

    def test_shared_root_boot(self):
        self.assertEqual(preflight.topology(fixture(), "179:2", "179:2")["layout"],
                         "unsupported-or-ambiguous")

    def test_missing_root(self):
        self.assertIsNone(preflight.topology(fixture(), "1:2", "179:1")["disk"])

    def test_missing_boot(self):
        self.assertEqual(preflight.topology(fixture(), "179:2", None)["layout"],
                         "unsupported-or-ambiguous")

    def test_ambiguous_root(self):
        dev = fixture()
        dev.append(dev[0])
        self.assertIsNone(preflight.topology(dev, "179:2", "179:1")["disk"])

    def test_boot_order(self):
        self.assertEqual(preflight.boot_order("BOOT_ORDER=0xf41\nOTHER=1"), "0xf41")
        self.assertIsNone(preflight.boot_order("BOOT_ORDER=0xf41\nBOOT_ORDER=0x1"))
        self.assertIsNone(preflight.boot_order("BOOT_ORDER=bad"))

    def test_revision(self):
        self.assertEqual(preflight.manifest_revision("RELEASE_REVISION=phase11.2-private-preview"),
                         "phase11.2-private-preview")
        self.assertIsNone(preflight.manifest_revision("RELEASE_REVISION=bad/path"))

    def test_device_tree_big_endian(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "property"
            p.write_bytes(b"\0\0\0\x01")
            self.assertEqual(preflight.read_u32(p), 1)
            p.write_bytes(b"\x01")
            self.assertIsNone(preflight.read_u32(p))

    def test_report_does_not_authorize_update(self):
        import json
        with patch.object(preflight, "command", side_effect=[
            json.dumps({"blockdevices": fixture()}), "179:2", "179:1",
            "BOOT_ORDER=0xf41"
        ]), patch.object(preflight, "read_text", return_value=None), \
             patch.object(preflight, "read_u32", return_value=None), \
             patch.object(preflight, "capacity", return_value={"available_bytes": 100}):
            r = preflight.make_report()
        self.assertIsNone(r["ota_eligible"])
        self.assertFalse(r["changes_applied"])
        self.assertEqual(r["status"], "inventory-only")


if __name__ == "__main__":
    unittest.main()
