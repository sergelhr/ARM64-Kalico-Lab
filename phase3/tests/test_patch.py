import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "port", Path(__file__).resolve().parents[1] / "overlay/files/patch_compatibility.py")
port = importlib.util.module_from_spec(spec)
spec.loader.exec_module(port)

class PatchTests(unittest.TestCase):
    def make_tree(self, root):
        for rel, changes in port.PATCHES.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(before for before, _ in changes))
    def test_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_tree(root)
            port.patch(root)
            for rel, changes in port.PATCHES.items():
                for before, after in changes:
                    self.assertNotIn(before, (root / rel).read_text())
                    self.assertIn(after, (root / rel).read_text())
    def test_drift_fails_before_any_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_tree(root)
            (root / port.RESONANCE).write_text("upstream changed")
            before = (root / port.HYBRID).read_text()
            with self.assertRaises(RuntimeError):
                port.patch(root)
            self.assertEqual(before, (root / port.HYBRID).read_text())

if __name__ == "__main__":
    unittest.main()
