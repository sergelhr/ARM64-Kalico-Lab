import importlib
import importlib.util
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import sys
import json

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT.parents[1]/"phase7g/files"))
from patch_protocol_ui import NEW_PANEL
sys.path.insert(0,str(ROOT.parents[1]/"phase2/overlay/files"))
from patch_configurator import READ_ONLY, PREVIEW_MUTATIONS
controls=importlib.import_module("patch")
usbpatch=importlib.import_module("patch-usb")
direct=importlib.import_module("patch-direct")
policy=importlib.import_module("arm-flash")
sys.modules["flash_policy"]=policy
broker=importlib.import_module("o2s-broker")
BOARD=broker.BOARD
SHA="a"*64

def fixture(root):
    panel=NEW_PANEL.replace("    return (\n",controls.HOOK+"    return (\n",1)
    panel=panel.replace("                {board != null && !supported",controls.PANEL+"                {board != null && !supported",1)
    panel=panel.replace("Configuration saving, automatic flashing and printer activation remain disabled.","Configuration saving is available in the final step. DFU flashing requires a separate short-lived operator authorization; printer activation remains disabled.")
    text={
        direct.FILES[0]: (
            "const previewQueries = new Set<string>("+json.dumps((*READ_ONLY,"mcu.firmwareReview"))+");\n"
            "const previewMutations = new Set<string>("+json.dumps((*PREVIEW_MUTATIONS,"printer.exportReviewBundle","mcu.candidateCompile","mcu.candidateFlash"))+");\n"
        ),
        usbpatch.FILES[0]: "import { boards as firmwareBoards, compileCandidate, flashCandidate } from '@/server/helpers/ratos-kalico-firmware';\n"+controls.ROUTES,
        usbpatch.FILES[1]:panel,
        usbpatch.FILES[2]:"existing helper",
        usbpatch.FILES[3]:"explicit armed DFU only",
    }
    for rel,s in text.items():
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s)

class DirectControls(unittest.TestCase):
    def test_patch_old_and_new_menus(self):
        for upgraded in (False,True):
            with self.subTest(upgraded=upgraded), tempfile.TemporaryDirectory() as d:
                root=Path(d);fixture(root)
                if upgraded: usbpatch.patch(root)
                direct.patch(root)
                panel=(root/usbpatch.FILES[1]).read_text()
                self.assertIn("Detect installed USB firmware",panel)
                self.assertIn("Automatic USB flash",panel)
                self.assertNotIn("--auto-usb",panel)
                self.assertNotIn("short-lived",panel)
                self.assertIn("firmwareBoard === 'ldo-orbitool-o2s-t0'",panel)
                guard=(root/direct.FILES[0]).read_text()
                allowed={}
                for line in guard.splitlines():
                    key,values=line.split(" = new Set<string>(",1)
                    allowed[key]=json.loads(values.removesuffix(");"))
                self.assertEqual(allowed["const previewQueries"],[*READ_ONLY,"mcu.firmwareReview","mcu.installedFirmware"])
                self.assertEqual(allowed["const previewMutations"],[*PREVIEW_MUTATIONS,"printer.exportReviewBundle","mcu.candidateCompile","mcu.candidateFlash","mcu.candidateIdentify"])
                self.assertIn("Continue to configuration review",panel)
                self.assertIn("confirmed: z.literal(true)",(root/usbpatch.FILES[0]).read_text())
                self.assertIn("No terminal authorization",panel)
                self.assertNotIn("mcu.flashViaPath",(root/direct.FILES[0]).read_text())

    def test_reject_invalid_request_before_hardware(self):
        for req in [
            {"action":"identify","board":BOARD,"confirmed":False},
            {"action":"flash","board":"unknown-board","confirmed":True,"sha256":SHA},
            {"action":"flash","board":BOARD,"confirmed":True,"sha256":"../bin"},
            {"action":"flash","board":BOARD,"confirmed":True,"sha256":SHA,"path":"/dev/ttyACM0"},
            {"action":"identify","board":BOARD,"confirmed":1},
            {"action":"erase","board":BOARD,"confirmed":True},
        ]:
            with patch.object(broker,"acquire_lock") as lock, self.assertRaises(RuntimeError):
                broker.dispatch(req,1000)
            lock.assert_not_called()

    def test_valid_request(self):
        self.assertEqual(broker.validate_request({"action":"identify","board":BOARD,"confirmed":True}),"identify")
        self.assertEqual(broker.validate_request({"action":"flash","board":BOARD,"confirmed":True,"sha256":SHA}),"flash")

    def test_active_klipper_refuses_without_serial(self):
        with patch.object(broker,"acquire_lock",return_value=9), patch.object(broker.os,"close"),\
                patch.object(policy,"inactive",side_effect=RuntimeError("Klipper active")),\
                patch.object(broker.usb,"probe") as probe:
            with self.assertRaisesRegex(RuntimeError,"Klipper active"):
                broker.dispatch({"action":"identify","board":BOARD,"confirmed":True},1000)
            probe.assert_not_called()

    def test_matching_dictionary_skips_write(self):
        d=json.dumps({"version":"v2026.12.00-1-gd13618c6","config":{"MCU":"stm32f072xb"}}).encode()
        with patch.object(policy,"read_candidate",return_value=b"approved"), patch.object(policy,"read_file",return_value=d),\
                patch.object(broker.usb,"no_dfu"), patch.object(broker.usb,"runtime_identity",return_value=("id","1-3","5",1)),\
                patch.object(broker.usb,"probe",return_value={"app":"Kalico","source_commit_matches":True,"dictionary_sha256":hashlib.sha256(d).hexdigest()}),\
                patch.object(broker.usb,"enter_bootloader") as boot:
            self.assertFalse(broker.flash(BOARD,SHA,1000)["written"])
            boot.assert_not_called()

if __name__=="__main__":unittest.main()
