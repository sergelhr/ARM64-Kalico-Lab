import importlib.util
from pathlib import Path
import tempfile
import unittest
import json
from types import SimpleNamespace
from unittest.mock import patch, Mock
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT.parents[1]/"phase7g/files"))
from patch_protocol_ui import NEW_PANEL
from usb_toolboard import wait_dfu, wait_runtime, no_dfu
import usb_toolboard as usb
import importlib
controls=importlib.import_module("patch")
upgrade=importlib.import_module("patch-usb")

class USBControls(unittest.TestCase):
    def test_patch_exact_current_menu(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            panel=NEW_PANEL.replace("    return (\n",controls.HOOK+"    return (\n",1)
            panel=panel.replace("                {board != null && !supported",controls.PANEL+"                {board != null && !supported",1)
            panel=panel.replace("Configuration saving, automatic flashing and printer activation remain disabled.","Configuration saving is available in the final step. DFU flashing requires a separate short-lived operator authorization; printer activation remains disabled.")
            content={
              upgrade.FILES[0]: "import { boards as firmwareBoards, compileCandidate, flashCandidate } from '@/server/helpers/ratos-kalico-firmware';\n"+controls.ROUTES,
              upgrade.FILES[1]:panel,
              upgrade.FILES[2]:"existing helper",
              upgrade.FILES[3]:"explicit armed DFU only",
            }
            for rel,s in content.items():
                p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s)
            upgrade.patch(root)
            final=(root/upgrade.FILES[1]).read_text()
            self.assertIn("Automatic USB flash",final)
            self.assertIn("installedFirmware.useQuery",final)
            self.assertIn("Continue to configuration review",final)
            self.assertIn("dictionarySha256",final)
            self.assertIn("--auto-usb",final)
            self.assertIn("--identify-only",final)
            with self.assertRaises(RuntimeError): upgrade.patch(root)

    def test_reject_preexisting_dfu(self):
        with patch.object(usb.subprocess,"run",return_value=type("Result",(),{"stdout":"Found DFU: [0483:df11]","stderr":""})()):
            with self.assertRaises(RuntimeError):no_dfu()
    def test_probe_uses_worker_and_validates_actual_report(self):
        report={"board":usb.BOARD,"host_commit":usb.PIN,"status":"identified",
                "mcu":"stm32f072xb","app":"Kalico","alias_present":True,
                "version":"v2026.12.00-1-gd13618c6","dictionary_sha256":"a"*64}
        with tempfile.TemporaryDirectory() as d, patch.object(usb,"REPORT",Path(d)), \
                patch.object(usb,"runtime_identity",return_value=("id","1-3","5",1)), \
                patch.object(usb,"identify_request",return_value=SimpleNamespace(returncode=0,stdout=json.dumps(report),stderr="")) as run, \
                patch.object(usb,"write_report") as write:
            result=usb.probe(usb.BOARD,Mock())
            self.assertEqual(result["app"],"Kalico")
            run.assert_called_once_with(usb.BOARD)
            write.assert_called_once()

    def test_probe_invalid_json_surfaces_actual_child_error(self):
        with tempfile.TemporaryDirectory() as d, patch.object(usb,"REPORT",Path(d)), \
                patch.object(usb,"runtime_identity",return_value=("id","1-3","5",1)), \
                patch.object(usb,"identify_request",return_value=SimpleNamespace(returncode=1,stdout="",stderr="Permission denied")), \
                patch.object(usb,"write_report") as write:
            with self.assertRaisesRegex(RuntimeError,"Permission denied"):
                usb.probe(usb.BOARD,Mock())
            self.assertIn("Permission denied",write.call_args.args[1]["error"])

    def test_probe_failed_json_preserves_reason(self):
        with tempfile.TemporaryDirectory() as d, patch.object(usb,"REPORT",Path(d)), \
                patch.object(usb,"runtime_identity",return_value=("id","1-3","5",1)), \
                patch.object(usb,"identify_request",return_value=SimpleNamespace(returncode=1,stdout='{"status":"unavailable","error":"No complete identify response"}',stderr="")), \
                patch.object(usb,"write_report"):
            with self.assertRaisesRegex(RuntimeError,"No complete identify response"):
                usb.probe(usb.BOARD,Mock())

    def test_wait_reject_changed_port(self):
        with patch.object(usb,"runtime_identity",return_value=("device","1-4","7",1)):
            with self.assertRaises(RuntimeError):wait_runtime(usb.BOARD,"1-3")
    def test_wait_accept_same_port(self):
        with patch.object(usb,"runtime_identity",return_value=("device","1-3","7",1)):
            self.assertEqual(wait_runtime(usb.BOARD,"1-3")[1],"1-3")

if __name__=="__main__":unittest.main()
