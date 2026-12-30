import json
from pathlib import Path
import tempfile
import unittest
import sys
import subprocess

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "phase5/overlay/files"
sys.path.insert(0, str(ASSETS))
import patch_phase5
from check_phase5 import AXIS_PINS

class Phase5Tests(unittest.TestCase):
    def test_profile(self):
        p = json.loads((ASSETS / "phase5-profile.json").read_text())
        self.assertEqual((p["printer"], p["size"], p["controlboard"]), ("v-core-3-hybrid", 400, "btt-manta-m8p-20"))
        self.assertFalse(p["performanceMode"])
        self.assertEqual(len(p["toolheads"]), 1)
        th = p["toolheads"][0]
        self.assertEqual((th["toolboard"], th["probe"], th["xEndstop"], th["thermistor"]), ("ldo-orbitool-o2s", "beacon", "endstop-toolboard", "PT1000"))
        self.assertEqual(th["filamentSensor"], {"id": "orbiter-smart-sensor", "connectedTo": "toolboard"})
        rails = {r["axis"]: r for r in p["rails"]}
        self.assertEqual(set(rails), set(AXIS_PINS) | {"extruder"})
        slots = {r["motorSlot"] for axis, r in rails.items() if axis != "extruder"}
        self.assertEqual(len(slots), 7)
        self.assertNotIn("motorSlot", rails["extruder"])
        self.assertEqual(rails["extruder"]["driver"], "LDO-2240-UART")
        self.assertTrue(all(r["driver"] == "BTT-TMC2209-13" for a,r in rails.items() if a != "extruder"))
        self.assertEqual(len({pin for pins in AXIS_PINS.values() for pin in pins}), 28)

    def test_patch_and_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = root / patch_phase5.DRIVER
            d.parent.mkdir(parents=True)
            d.write_text(patch_phase5.ANCHOR)
            e = root / "configuration/extruders/orbiter-2.cfg"
            e.parent.mkdir(parents=True)
            e.write_text('# "title": "Orbiter 2"\n[extruder]\nrotation_distance: 4.63\n')
            h = root / "configuration/hotends/rapido-plus-uhf.cfg"
            h.parent.mkdir(parents=True)
            h.write_text('# "title": "Phaetus Rapido Plus UHF"\n[extruder]\nsensor_type: PT1000\n')
            patch_phase5.patch(root)
            self.assertIn("rref: 12000", d.read_text())
            self.assertIn("ldo-orbitool-o2s", d.read_text())
            self.assertIn("rotation_distance: 4.69", (e.parent / "orbiter-2-5.cfg").read_text())
            self.assertIn("review", (h.parent / "rapido-2-uhf-pt1000.cfg").read_text())
            with self.assertRaises(RuntimeError):
                patch_phase5.patch(root)

    def test_overlay_only_injects_phase5(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["bash", str(ROOT / "phase5/assemble-overlay.sh"), tmp], check=True)
            self.assertIn("patch_phase5.py", (Path(tmp) / "20-configurator").read_text())
            self.assertNotIn("patch_phase5.py", (ROOT / "phase2/overlay/20-configurator").read_text())
            self.assertTrue((Path(tmp) / "50-hardware-review").is_file())
            with self.assertRaises(subprocess.CalledProcessError):
                subprocess.run(["bash", str(ROOT / "phase5/assemble-overlay.sh"), tmp], check=True)

if __name__ == "__main__":
    unittest.main()
