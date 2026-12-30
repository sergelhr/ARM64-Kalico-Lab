import configparser
import importlib.util
import pathlib
import unittest

p = pathlib.Path(__file__).resolve().parents[1] / "overlay/files/configure_phase6b.py"
spec = importlib.util.spec_from_file_location("configure_phase6b", p)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class Policies(unittest.TestCase):
    def setUp(self):
        self.base = "[server]\nhost: 0.0.0.0\n\n[update_manager klipper]\npinned_commit: " + "d"*40 + "\n"
        self.pins = ("a"*40, "b"*40, "c"*40)

    def test_append_and_preserve(self):
        text = mod.configure(self.base, *self.pins)
        self.assertTrue(text.startswith(self.base))
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(text)
        self.assertEqual(parser["update_manager beacon"]["pinned_commit"], self.pins[0])
        self.assertEqual(parser["update_manager KlipperScreen"]["pinned_commit"], self.pins[1])
        self.assertEqual(parser["update_manager moonraker"]["pinned_commit"], self.pins[2])
        self.assertEqual(parser["update_manager klipper"]["pinned_commit"], "d"*40)
        self.assertNotIn("install_script", parser["update_manager beacon"])
        self.assertEqual(mod.configure(text, *self.pins), text)

    def test_reject_conflicting_existing(self):
        with self.assertRaises(ValueError):
            mod.configure(self.base + "\n[ update_manager  Beacon ]\npath: ~/other\n", *self.pins)

    def test_reject_short_pin(self):
        with self.assertRaises(ValueError):
            mod.configure(self.base, "bad", *self.pins[1:])

    def test_reject_duplicate(self):
        with self.assertRaises(ValueError):
            mod.configure(self.base + "\n[update_manager beacon]\n\n[update_manager BEACON]\n", *self.pins)


if __name__ == "__main__":
    unittest.main()
