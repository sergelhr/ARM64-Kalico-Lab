import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlay" / "files"))
from pin_moonraker import pin_config


class FirmwarePinTests(unittest.TestCase):
    pin = "d13618c659f49b1a9235c80a5b16fc4cc6967952"
    base = "[server]\n# retain comment\nport: 7125\n\n[update_manager mainsail]\ntype: web\n"

    def test_append_and_preserve(self):
        result = pin_config(self.base, self.pin)
        self.assertTrue(result.startswith(self.base))
        self.assertIn("[update_manager klipper]\nchannel: dev\npinned_commit: " + self.pin, result)

    def test_idempotent(self):
        first = pin_config(self.base, self.pin)
        self.assertEqual(pin_config(first, self.pin), first)

    def test_existing_policy_refused(self):
        for suffix in (
            "\n[update_manager klipper]\nchannel: stable\n",
            "\n  [update_manager   klipper] # comment\nchannel: dev\n",
        ):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                pin_config(self.base + suffix, self.pin)

    def test_duplicate_header_refused(self):
        with self.assertRaises(ValueError):
            pin_config(self.base + "\n[update_manager klipper]\n[update_manager klipper]\n", self.pin)

    def test_invalid_sha(self):
        for pin in ("main", "deadbeef", "f" * 41):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                pin_config(self.base, pin)


if __name__ == "__main__":
    unittest.main()
