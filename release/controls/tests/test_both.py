"""Both direct USB identities, exact transport/address, no real device I/O."""
import hashlib
import importlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from test_direct import fixture, direct, policy, broker, usbpatch, SHA
both = importlib.import_module("patch-both")
MANTA = "btt-manta-m8p-20"
O2S = "ldo-orbitool-o2s-t0"
VERSION = "v2026.12.00-1-gd13618c6"
RUNTIME = ("id", "1-3", "5", 1)

def dictionary(board):
    return json.dumps({"version": VERSION, "config": {"MCU": broker.usb.IDS[board][0]}}).encode()

class BothBoards(unittest.TestCase):
    def test_patch_from_direct_menu(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fixture(root); direct.patch(root); both.patch(root)
            panel = (root / usbpatch.FILES[1]).read_text()
            routes = (root / usbpatch.FILES[0]).read_text()
            helper = (root / usbpatch.FILES[2]).read_text()
            self.assertIn("Detect installed USB firmware", panel)
            self.assertIn("Firmware already matches", panel)
            self.assertIn("disabled={!confirmed || action != null || dictionaryMatches}", panel)
            self.assertIn("Automatic USB flash", panel)
            for stale in ("short-lived", "armed DFU", "ratos-kalico-arm-flash", "YOUR_DFU_PATH", "Manta manual DFU"):
                self.assertNotIn(stale, panel)
            self.assertNotIn("control.sock", helper)
            self.assertIn("requestUsb(board, 'flash', sha256)", helper)
            self.assertIn("identifyCandidate(input.board)", routes)
            self.assertIn("board: z.enum(firmwareBoards), confirmed: z.literal(true)", routes)
            self.assertIn("printer activation remains disabled", panel)

    def test_both_exact_ids_and_unknown_rejected(self):
        for board in (MANTA, O2S):
            self.assertEqual(broker.validate_request({"action":"identify","board":board,"confirmed":True}), "identify")
            self.assertEqual(broker.validate_request({"action":"flash","board":board,"confirmed":True,"sha256":SHA}), "flash")
        for board in ("btt-manta-m8p", "ldo-orbitool-o2s-t1", "/dev/ttyACM0", [], None):
            with self.assertRaises(RuntimeError):
                broker.validate_request({"action":"identify","board":board,"confirmed":True})

    def test_skip_matching_both(self):
        for board in (MANTA, O2S):
            d = dictionary(board)
            with self.subTest(board=board), patch.object(policy,"read_candidate",return_value=b"approved"), patch.object(policy,"read_file",return_value=d), \
                 patch.object(broker.usb,"no_dfu"), patch.object(broker.usb,"runtime_identity",return_value=RUNTIME), \
                 patch.object(broker.usb,"probe",return_value={"app":"Kalico","source_commit_matches":True,"dictionary_sha256":hashlib.sha256(d).hexdigest()}), \
                 patch.object(broker.usb,"enter_bootloader") as boot, patch.object(broker.subprocess,"run") as run:
                self.assertFalse(broker.flash(board,SHA,1000)["written"])
                boot.assert_not_called(); run.assert_not_called()

    def test_manta_exact_port_offset_and_readback(self):
        d = dictionary(MANTA)
        prior = {"app":"Kalico","source_commit_matches":True,"dictionary_sha256":"b"*64}
        final = {"app":"Kalico","source_commit_matches":True,"dictionary_sha256":hashlib.sha256(d).hexdigest(),"version":VERSION}
        with patch.object(policy,"read_candidate",return_value=b"approved") as read, patch.object(policy,"read_file",return_value=d), \
             patch.object(policy,"inactive"), patch.object(broker.usb,"no_dfu"), \
             patch.object(broker.usb,"runtime_identity",return_value=RUNTIME), patch.object(broker.usb,"probe",side_effect=[prior,final]), \
             patch.object(broker.usb,"enter_bootloader") as boot, patch.object(broker.usb,"wait_dfu",return_value="ABCD"), \
             patch.object(policy,"scan",return_value="ABCD"), patch.object(broker.usb,"wait_runtime") as returned, \
             patch.object(broker.subprocess,"run",return_value=Mock(returncode=0,stdout="",stderr="")) as run:
            self.assertTrue(broker.flash(MANTA,SHA,1000)["written"])
            read.assert_called_once_with(MANTA,SHA,1000)
            boot.assert_called_once_with(RUNTIME)
            returned.assert_called_once_with(MANTA,"1-3")
            cmd=run.call_args.args[0]
            self.assertEqual(cmd[:14],[policy.DFU,"-R","-d",",0483:df11","-p","1-3","-S",",ABCD","-a","0","-s","0x08020000:leave","-D",cmd[13]])

    def test_wrong_dictionary_rejected_before_usb(self):
        with patch.object(policy,"read_candidate",return_value=b"approved"), patch.object(policy,"read_file",return_value=dictionary(O2S)), \
             patch.object(broker.usb,"no_dfu") as no_dfu:
            with self.assertRaisesRegex(RuntimeError,"selected MCU"):
                broker.flash(MANTA,SHA,1000)
            no_dfu.assert_not_called()

    def test_manta_relay_pin_rejected_before_usb(self):
        d = json.loads(dictionary(MANTA)); d["config"]["INITIAL_PINS"] = "PD14"
        with patch.object(policy,"read_candidate",return_value=b"approved"), patch.object(policy,"read_file",return_value=json.dumps(d).encode()), \
             patch.object(broker.usb,"no_dfu") as no_dfu:
            with self.assertRaisesRegex(RuntimeError,"startup pins"):
                broker.flash(MANTA,SHA,1000)
            no_dfu.assert_not_called()

    def test_observed_manta_h723_one_mib_map(self):
        listing = ('Found DFU: [0483:df11] ver=0200, devnum=14, cfg=1, intf=0, path="1-1.4", alt=1, name="@Option Bytes   /0x5200201C/01*88 e", serial="325138353531"\n'
                   'Found DFU: [0483:df11] ver=0200, devnum=14, cfg=1, intf=0, path="1-1.4", alt=0, name="@Internal Flash   /0x08000000/8*128Kg", serial="325138353531"')
        self.assertEqual(policy.identify(listing,MANTA,"1-1.4"),"325138353531")

    def test_manta_dfu_wrong_map(self):
        listing='Found DFU: [0483:df11] path="1-3", alt=0, name="@Internal Flash /0x08000000/064*002Kg", serial="ABC"'
        with self.assertRaisesRegex(RuntimeError,"capacity"):
            policy.identify(listing,MANTA,"1-3")
        listing=listing.replace("064*002Kg","004*128Kg")
        self.assertEqual(policy.identify(listing,MANTA,"1-3"),"ABC")
        self.assertEqual(policy.identify(listing.replace("004*128Kg","008*128Kg"),MANTA,"1-3"),"ABC")
        with self.assertRaisesRegex(RuntimeError,"capacity"):
            policy.identify(listing.replace("004*128Kg","016*128Kg"),MANTA,"1-3")

if __name__ == "__main__":
    unittest.main()
