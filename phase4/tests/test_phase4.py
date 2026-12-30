from pathlib import Path
import tempfile
import unittest
import sys
import json
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "overlay/files"))
import patch_phase4
import check_cli

class TestPhase4(unittest.TestCase):
    def test_patch_and_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, changes in patch_phase4.PATCHES.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("\n".join(old for old, _ in changes))
            patch_phase4.patch(root)
            for name, changes in patch_phase4.PATCHES.items():
                for old, new in changes:
                    self.assertNotIn(old, (root / name).read_text())
                    self.assertIn(new, (root / name).read_text())
            with self.assertRaises(RuntimeError):
                patch_phase4.patch(root)
    def test_cli_protocol(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "stdout"
            p.write_text(json.dumps({"result":"success", "payload":{"printability":"READY","generatorVersion":"2.8.0","isProcessed":False}}))
            check_cli.check(p)
            p.write_text(json.dumps({"result":"error"}))
            with self.assertRaises(AssertionError): check_cli.check(p)
if __name__ == "__main__":
    unittest.main()
