import importlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
worker=importlib.import_module("identify-worker")
PI=SimpleNamespace(pw_name="pi",pw_uid=1000,pw_gid=1000,pw_dir="/home/pi")

class IdentityWorker(unittest.TestCase):
    def test_health_never_touches_hardware(self):
        with patch.object(worker.pwd,"getpwnam",return_value=PI),\
             patch.object(worker.os,"getuid",return_value=1000),\
             patch.object(worker.os,"geteuid",return_value=1000),\
             patch.object(worker.os,"getgroups",return_value=[20]),\
             patch.object(worker.grp,"getgrnam",return_value=SimpleNamespace(gr_gid=20)),\
             patch.object(worker.subprocess,"run",return_value=SimpleNamespace(returncode=0,stdout="native-ready\n",stderr="")) as call:
            d=worker.run({"action":"health"})
            self.assertEqual(d["uid"],1000)
            self.assertTrue(d["native_ready"])
            self.assertEqual(call.call_count,1)
            cmd=call.call_args.args[0]
            self.assertEqual(cmd[:2],["/home/pi/klippy-env/bin/python","-c"])
            self.assertIn("chelper.get_ffi()",cmd[2])
            self.assertNotIn("firmware_identify",cmd[2])

    def test_reject_arbitrary_board_or_command(self):
        for req in ({"action":"flash","board":"ldo-orbitool-o2s-t0"},
                    {"action":"identify","board":"../etc/passwd"},
                    {"action":"identify","board":"ldo-orbitool-o2s-t0","path":"/dev/ttyACM0"}):
            with self.assertRaises(RuntimeError):worker.validate(req)

    def test_refuse_running_klipper(self):
        with patch.object(worker.pwd,"getpwnam",return_value=PI),\
             patch.object(worker.os,"getuid",return_value=1000),\
             patch.object(worker.os,"geteuid",return_value=1000),\
             patch.object(worker.os,"getgroups",return_value=[20]),\
             patch.object(worker.grp,"getgrnam",return_value=SimpleNamespace(gr_gid=20)),\
             patch.object(worker.subprocess,"run",return_value=SimpleNamespace(returncode=0,stdout="active")) as call:
            with self.assertRaisesRegex(RuntimeError,"Stop Klipper"):
                worker.run({"action":"identify","board":"ldo-orbitool-o2s-t0"})
            self.assertEqual(call.call_count,1)

    def test_service_has_no_root_privileges(self):
        unit=(ROOT/"ratos-kalico-identify@.service").read_text()
        self.assertIn("User=pi",unit)
        self.assertIn("SupplementaryGroups=dialout",unit)
        self.assertIn("NoNewPrivileges=yes",unit)
        self.assertIn("ProtectSystem=strict",unit)
        self.assertIn("SocketMode=0600",(ROOT/"ratos-kalico-identify.socket").read_text())

if __name__=="__main__":unittest.main()
