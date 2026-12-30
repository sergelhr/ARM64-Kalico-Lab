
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
