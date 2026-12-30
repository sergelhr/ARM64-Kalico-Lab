import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

P = Path(__file__).resolve().parents[1] / "overlay/files/check_phase7_runtime.py"
spec = importlib.util.spec_from_file_location("phase7_runtime", P)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.repo = root / "repo"
        self.klipper = root / "klipper"
        self.source = self.repo / "configuration/klippy"
        self.extras = self.klipper / "klippy/extras"
        self.source.mkdir(parents=True)
        self.extras.mkdir(parents=True)
        self.audit = {
            "non_native_section_prefixes": sorted(mod.NAMES | {"beacon"}),
            "operational": False,
            "hardware_tested": False,
        }
        for name in mod.NAMES:
            source = "def load_config(config): pass\n"
            if name == "named_offsets":
                source += "class Named:\n    def _handle_motor_off(self): pass\n"
            if name == "resonance_generator":
                source += "from klippy.toolhead import ToolHead\n"
            if name == "ratos":
                source += "# BedMesh.ZMesh(org_mesh.get_mesh_params(), org_mesh.get_profile_name())\n"
            (self.source / (name + ".py")).write_text(source)

    def test_inventory(self):
        result = mod.inspect_sources(self.repo, self.klipper, self.audit)
        self.assertEqual(len(result), 9)
        self.assertEqual({name for name, rec in result.items()
                          if rec["disposition"] == "link-cache-only"}, {"fastconfig"})
        self.assertEqual(len(result["ratos"]["sha256"]), 64)

    def test_audit_changed(self):
        self.audit["non_native_section_prefixes"].append("unexpected")
        with self.assertRaises(RuntimeError):
            mod.inspect_sources(self.repo, self.klipper, self.audit)

    def test_operational_config_rejected(self):
        self.audit["operational"] = True
        with self.assertRaises(RuntimeError):
            mod.inspect_sources(self.repo, self.klipper, self.audit)

    def test_no_overwrite_even_broken_symlink(self):
        (self.extras / "fastconfig.py").symlink_to(self.source / "missing")
        with self.assertRaises(RuntimeError):
            mod.inspect_sources(self.repo, self.klipper, self.audit)

    def test_no_package_collision(self):
        (self.extras / "ratos").mkdir()
        with self.assertRaises(RuntimeError):
            mod.inspect_sources(self.repo, self.klipper, self.audit)

    def test_old_motor_off_rejected(self):
        p = self.source / "named_offsets.py"
        p.write_text(p.read_text().replace("_handle_motor_off(self)", "_handle_motor_off(self, print_time)"))
        with self.assertRaises(RuntimeError):
            mod.inspect_sources(self.repo, self.klipper, self.audit)

    def test_optional_import_failure_distinguished(self):
        with patch.object(mod.subprocess, "run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = "ImportError: incompatible API"
            result = mod.probe_import("ratos", self.source, self.source, self.klipper)
        self.assertEqual(result["result"], "failed")
        self.assertIn("ImportError", result["error"])

    def test_live_link_policy(self):
        (self.extras / "fastconfig.py").symlink_to(self.source / "fastconfig.py")
        with patch.object(mod, "import_one") as importer:
            mod.verify_installed(self.repo, self.klipper)
            importer.assert_called_once_with("fastconfig", self.source, None)
        (self.extras / "named_offsets.py").symlink_to(self.source / "named_offsets.py")
        with self.assertRaises(RuntimeError):
            mod.verify_installed(self.repo, self.klipper)

if __name__ == "__main__":
    unittest.main()
