import hashlib
import importlib.util
import os
import re
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
def load(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/(name+".py"))
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

flash=load("arm-flash")
check=load("firmware-check")

def listing(path="1-1.4",serial="ABCDEF123456",size="04*128Kg",alt=0):
    return f'Found DFU: [0483:df11] ver=0200, devnum=5, cfg=1, intf=0, path="{path}", alt={alt}, name="@Internal Flash   /0x08000000/{size}", serial="{serial}"'

class Controls(unittest.TestCase):
    def test_exact_dfu_identity(self):
        self.assertEqual(flash.identify(listing(),"btt-manta-m8p-20","1-1.4"),"ABCDEF123456")
        self.assertEqual(flash.identify(listing(size="064*002Kg"),"ldo-orbitool-o2s-t0","1-1.4"),"ABCDEF123456")
        for text,board,path in [
            ("","btt-manta-m8p-20","1-1.4"),
            (listing(),"btt-manta-m8p-20","1-1.3"),
            (listing(),"ldo-orbitool-o2s-t0","1-1.4"),
            (listing()+"\n"+listing(path="1-2"),"btt-manta-m8p-20","1-1.4"),
            (listing(size="04*128Ka"),"btt-manta-m8p-20","1-1.4"),
            (listing(alt=1),"btt-manta-m8p-20","1-1.4"),
        ]:
            with self.assertRaises(RuntimeError):flash.identify(text,board,path)

    def test_root_copy_only_exact_approved_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)/"firmware";base.mkdir()
            p=base/"btt-manta-m8p-20";p.mkdir()
            file=p/"klipper.bin";data=b"x"*2048;file.write_bytes(data)
            old=flash.BASE
            try:
                flash.BASE=str(base)
                self.assertEqual(flash.read_candidate(p.name,hashlib.sha256(data).hexdigest(),os.getuid()),data)
                with self.assertRaises(RuntimeError):flash.read_candidate(p.name,"0"*64,os.getuid())
                file.unlink();file.symlink_to("/etc/passwd")
                with self.assertRaises(OSError):flash.read_candidate(p.name,"0"*64,os.getuid())
            finally:flash.BASE=old

    def test_no_relay_startup_config(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/".config"
            s='CONFIG_MACH_STM32H723=y\nCONFIG_MCU="stm32h723xx"\nCONFIG_USB=y\nCONFIG_USBSERIAL=y\nCONFIG_USB_SERIAL_NUMBER="btt-manta-m8p-20"\nCONFIG_FLASH_APPLICATION_ADDRESS=0x8020000\nCONFIG_CLOCK_REF_FREQ=25000000\nCONFIG_INITIAL_PINS=""\n'
            p.write_text(s)
            self.assertEqual(check.config("btt-manta-m8p-20",p)[1],0x08020000)
            p.write_text(s.replace('CONFIG_INITIAL_PINS=""','CONFIG_INITIAL_PINS="PD14"'))
            with self.assertRaises(ValueError):check.config("btt-manta-m8p-20",p)

    def test_pinned_config_checksums(self):
        actual = re.findall(r"\bsha=([0-9a-f]+)", (ROOT/"compile-firmware.sh").read_text())
        previous = re.findall(r"\bsha=([0-9a-f]+)", (ROOT.parents[1]/"phase7e/compile-candidates.sh").read_text())
        self.assertEqual(len(actual), 2)
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in actual))
        self.assertEqual(actual, previous)

    def test_no_legacy_mutation_unlock(self):
        src=(ROOT/"patch.py").read_text()
        self.assertIn('"mcu.candidateCompile", "mcu.candidateFlash"',src)
        self.assertNotIn('"mcu.flashViaPath",',src)
        self.assertIn("confirmed: z.literal(true)",src)
        shell=(ROOT/"compile-firmware.sh").read_text()
        self.assertNotIn("make flash",shell)
        self.assertIn("make -j2",shell)

if __name__=="__main__":unittest.main()
