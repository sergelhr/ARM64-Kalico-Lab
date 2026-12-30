import ast
from pathlib import Path
import sys
import tempfile
import unittest
root=Path(__file__).resolve().parents[2]
files=root/"phase7e/overlay/files"
sys.path[:0]=[str(files),str(root/"phase7e")]
import firmware_identify as fw
import patch_firmware_review as patch
import check_compile as c

class Review(unittest.TestCase):
    def test_hash_rejection_no_writes(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            for name in patch.BEFORE:
                p=base/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text("changed")
            with self.assertRaises(RuntimeError): patch.patch(base)
            self.assertTrue(all((base/n).read_text()=="changed" for n in patch.BEFORE))

    def test_only_read_report_query(self):
        self.assertIn("fs.readFileSync",patch.ROUTE)
        for token in ("exec(", "fetch(", "runSudoScript", "writeFile", "flash", "systemctl"):
            self.assertNotIn(token,patch.ROUTE)
        self.assertIn("mcu.firmwareReview.useQuery",patch.PANEL)
        self.assertNotIn("useMutation",patch.PANEL)
        self.assertIn("protocol compatibility",patch.PANEL)

    def test_no_reset_flash_or_uart_programmer(self):
        tree=ast.parse((files/"firmware_identify.py").read_text())
        attrs={n.attr for n in ast.walk(tree) if isinstance(n,ast.Attribute)}
        self.assertFalse(attrs & {"reset","flash","connect_uart","stk500v2_leave","send","raw_send"})
        self.assertIn("_start_session",attrs)

    def test_source_match_not_protocol(self):
        d=fw.classify("v2026.12.00-1-gd13618c6","Kalico","stm32h723xx","stm32h723xx")
        self.assertTrue(d["source_commit_matches"] and d["mcu_matches"] and d["app_is_kalico"])
        self.assertIsNone(d["protocol_compatible"])
        d=fw.classify("v0.13.0-1-g1234567","Klipper","stm32f072xb","stm32h723xx")
        self.assertFalse(d["source_commit_matches"] or d["mcu_matches"] or d["app_is_kalico"])

    def test_unknown_usb_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError): fw.identity("btt-manta-m8p-20",Path(d))
            with self.assertRaises(KeyError): fw.identity("arbitrary",Path(d))

    def test_compile_config_gate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/".config"
            p.write_text('CONFIG_MACH_STM32H723=y\nCONFIG_MCU="stm32h723xx"\nCONFIG_USB=y\nCONFIG_USBSERIAL=y\nCONFIG_USB_SERIAL_NUMBER="btt-manta-m8p-20"\nCONFIG_FLASH_APPLICATION_ADDRESS=0x8020000\nCONFIG_CLOCK_REF_FREQ=25000000\nCONFIG_INITIAL_PINS="PD14"\n')
            self.assertEqual(c.check("btt-manta-m8p-20",p)["mcu"],"stm32h723xx")
            p.write_text(p.read_text().replace("0x8020000","0x8000000"))
            with self.assertRaises(AssertionError): c.check("btt-manta-m8p-20",p)

    def test_bench_confirmation_and_service_inactive(self):
        text=(files/"ratos-kalico-firmware-review").read_text()
        self.assertIn("--bench-isolated",text)
        self.assertIn("== inactive",text)
        self.assertNotIn("systemctl stop",text)
        self.assertNotIn("systemctl start",text)
        self.assertIn("runuser -u pi",text)

if __name__=="__main__": unittest.main()
