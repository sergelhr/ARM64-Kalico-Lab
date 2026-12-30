import ast
import pathlib
import sys
import tempfile
import unittest
root=pathlib.Path(__file__).resolve().parents[2]
files=root/"phase7d/overlay/files"
sys.path[:0]=[str(files),str(root/"phase7c/overlay/files")]
import patch_phase7d as p

class Review(unittest.TestCase):
    def test_hash_rejection_no_writes(self):
        with tempfile.TemporaryDirectory() as d:
            base=pathlib.Path(d)/"configuration/klippy"
            base.mkdir(parents=True)
            for name in p.SOURCE_HASHES: (base/name).write_text("wrong")
            with self.assertRaises(RuntimeError): p.patch(d)
            self.assertTrue(all((base/n).read_text()=="wrong" for n in p.SOURCE_HASHES))
    def test_alias_exact(self):
        lines=[l for l in (files/"99-ratos-kalico-board-aliases.rules").read_text().splitlines() if not l.startswith("#")]
        self.assertEqual(len(lines),2)
        for line,serial,alias in zip(lines,
            ["Klipper_stm32h723xx_btt-manta-m8p-20","Klipper_stm32f072xb_ldo-orbitool-o2s-t0"],
            ["btt-manta-m8p-20","ldo-orbitool-o2s-t0"]):
            self.assertIn(f'ENV{{ID_SERIAL}}=="{serial}"',line)
            self.assertIn(f'SYMLINK+="RatOS/{alias}"',line)
            self.assertNotIn("RUN",line)
    def test_pins(self):
        lines=[l for l in (files/"phase7d-pygam.txt").read_text().splitlines() if not l.startswith("#")]
        self.assertEqual(len(lines),3)
        for line in lines: self.assertRegex(line,r"^[A-Za-z0-9-]+==[0-9.]+ --hash=sha256:[0-9a-f]{64}$")
    def test_python_syntax(self):
        for f in files.glob("*.py"): ast.parse(f.read_text(),filename=str(f))
    def test_no_udev_trigger(self):
        s=(root/"phase7d/overlay/77-remaining-runtime").read_text()
        self.assertNotIn("udevadm trigger",s)
        self.assertNotIn("udevadm control",s)
        self.assertIn('RATOS_HEAT_SOAK_LIVE_LOAD=blocked',s)
        self.assertIn('RATOS_RESONANCE_LIVE_LOAD=blocked',s)

if __name__=="__main__": unittest.main()
