"""Static catalogue, configuration migration and mocked USB/DFU policy tests."""
import hashlib
import importlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from test_direct import fixture,direct,policy
from test_both import both
import catalogue as cat
import catalogue_usb as usb
patcher=importlib.import_module("patch-catalogue")
broker=importlib.import_module("catalogue-broker")

def dfu(port="1-1.4",size="8*128Kg"):
    return f'Found DFU: [0483:df11] path="{port}", alt=0, name="@Internal Flash   /0x08000000/{size}", serial="ABCDEF"'

class CatalogueTests(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(len(cat.PROFILES),66)
        self.assertEqual(len({p["base"] for p in cat.PROFILES.values()}),49)
        self.assertEqual(len([p for p in cat.PROFILES.values() if p["method"]=="stm32-auto"]),42)
        self.assertTrue(cat.profile("btt-manta-m8p-20")["hardware_tested"])
        self.assertTrue(cat.profile("ldo-orbitool-o2s-t0")["hardware_tested"])
        self.assertEqual(cat.profile("ldo-orbitool-o2s-t1")["mcu"],"stm32f072xb")
        self.assertEqual(cat.profile("ldo-nitehawk-36-t1")["address"],0x10004000)
        self.assertEqual(cat.profile("ldo-nitehawk-36-t1")["binary"],"klipper.bin")
        self.assertEqual(cat.profile("prusa-einsy")["binary"],"klipper.elf.hex")
        self.assertEqual(cat.profile("klipper_host_mcu")["binary"],"klipper.elf")
        self.assertEqual(cat.profile("btt-sb-2209-10-rp-t0")["binary"],"klipper.uf2")
        self.assertEqual(cat.profile("btt-sb-2209-10-stm-t1")["base"],"btt-sb-2209-10-stm32")
        self.assertEqual(cat.profile("prusa-buddy")["method"],"board-manual")
        self.assertEqual(cat.profile("btt-ebb42-11-t0")["method"],"dfu-manual")

    def test_all_upstream_disabled_profiles_do_not_auto_flash(self):
        for p in cat.PROFILES.values():
            if not p["upstream_automatic"]:
                self.assertNotEqual(p["method"],"stm32-auto")
        for p in cat.PROFILES.values():
            if p["method"]=="stm32-auto":
                self.assertTrue(p["native_usb"])
                self.assertEqual(p["initial_pins"],"")

    def test_reject_manual_and_arbitrary_requests_before_lock(self):
        for board in ("btt-skr-14","btt-ebb42-11-t0","ldo-nitehawk-36-t1","prusa-einsy","../etc/passwd"):
            with patch.object(broker.legacy,"acquire_lock") as lock, self.assertRaises(ValueError):
                broker.dispatch({"action":"flash","board":board,"sha256":"a"*64,"confirmed":True},1000)
            lock.assert_not_called()
        for board in ("btt-ebb42-12-t1","btt-octopus-11","btt-manta-m8p-20"):
            self.assertEqual(broker.validate_request({"action":"flash","board":board,"sha256":"a"*64,"confirmed":True})["method"],"stm32-auto")

    def test_flash_maps(self):
        self.assertEqual(usb.dfu_map(dfu(),"btt-manta-m8p-20","1-1.4",43216),"ABCDEF")
        self.assertEqual(usb.dfu_map(dfu(size="64*2Kg"),"btt-ebb42-12-t1","1-1.4",40000),"ABCDEF")
        self.assertEqual(usb.dfu_map(dfu(size="256*2Kg"),"btt-manta-m5p","1-1.4",40000),"ABCDEF")
        for listing,board,n in (
            (dfu(port="1-1.3"),"btt-manta-m8p-20",40000),
            (dfu(size="16*128Kg"),"btt-manta-m8p-20",40000),
            (dfu(size="8*128Kg").replace("128Kg","128Ka"),"btt-manta-m8p-20",40000),
            (dfu()+"\n"+dfu(port="1-1.3"),"btt-manta-m8p-20",40000),
            (dfu(size="8*128Kg"),"btt-manta-m8p-20",1024*1024),
            (dfu(size="8*128Kg"),"btt-octopus-11",40000), # wrong sector start alignment and capacity
            (dfu(size="4*16Kg,1*64Kg,3*128Kg"),"prusa-buddy",40000),
        ):
            with self.assertRaises(ValueError): usb.dfu_map(listing,board,"1-1.4",n)

    def test_legacy_board_routes_unchanged(self):
        for board in cat.LEGACY:
            with patch.object(broker.legacy,"flash",return_value={"written":False}) as f:
                self.assertFalse(broker.flash(board,"a"*64,1000)["written"])
                f.assert_called_once_with(board,"a"*64,1000)

    def test_generic_flash_matching_skip_and_port_guard(self):
        board="btt-ebb42-12-t1";p=cat.profile(board)
        blob=b"x"*4096;digest=hashlib.sha256(blob).hexdigest()
        cfg=(f'{p["select"]}=y\nCONFIG_MCU="{p["mcu"]}"\nCONFIG_FLASH_APPLICATION_ADDRESS=0x8000000\nCONFIG_CLOCK_REF_FREQ=8000000\nCONFIG_USB=y\nCONFIG_USBSERIAL=y\nCONFIG_USB_SERIAL_NUMBER="{board}"\nCONFIG_USB_VENDOR_ID=0x1d50\nCONFIG_USB_DEVICE_ID=0x614e\nCONFIG_INITIAL_PINS=""\n').encode()
        dictionary=json.dumps({"version":"v2026.12.00-1-gd13618c6","config":{"MCU":p["mcu"]},"commands":{"x":1},"responses":{"y":2}}).encode()
        report={"app":"Kalico","source_commit_matches":True,"dictionary_sha256":hashlib.sha256(dictionary).hexdigest()}
        with patch.object(policy,"read_file",side_effect=[blob,cfg,dictionary]), patch.object(usb,"runtime_identity",return_value=("id","1-3","5",1)),patch.object(usb,"probe",return_value=report),patch.object(broker.transport,"enter_bootloader") as boot:
            self.assertFalse(broker.flash(board,digest,1000)["written"])
            boot.assert_not_called()
        with patch.object(policy,"read_file",side_effect=[blob,cfg,dictionary]), patch.object(usb,"runtime_identity",side_effect=[("id","1-3","5",1),("id","1-4","5",1)]),patch.object(usb,"probe",return_value=report),patch.object(broker.transport,"enter_bootloader") as boot:
            with self.assertRaises(ValueError): broker.flash(board,digest,1000)
            boot.assert_not_called()

    def test_full_ui_patch(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);fixture(root);direct.patch(root);both.patch(root)
            (root/"src/helpers").mkdir(parents=True,exist_ok=True)
            patcher.patch(root)
            panel=(root/patcher.PANEL).read_text()
            generated=(root/patcher.CAT).read_text()
            self.assertIn("resolveFirmwareBoard(board?.id",panel)
            self.assertIn("Firmware already matches",panel)
            self.assertIn("profile?.manual_steps",panel)
            self.assertIn("currentCandidate.download",panel)
            self.assertIn("btt-ebb42-12-t1",generated)
            self.assertIn("klipper_host_mcu",generated)
            self.assertNotIn("short-lived",panel)
            self.assertNotIn("ratos-kalico-arm-flash",panel)
            self.assertNotIn("control.sock",(root/patcher.HELPER).read_text())

if __name__=="__main__":unittest.main()
