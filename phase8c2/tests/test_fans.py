import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import check_fans as f

class FanTests(unittest.TestCase):
    def test_config(self):
        cfg=f.render({s:f.h.BY_ID[s] for s in f.b.BOARDS})
        f.verify_config(cfg)
        for replacement in (cfg.replace("max_power: 0.5","max_power: 1.0"),
                            cfg.replace("pin: !toolboard_t0:PB15","pin: toolboard_t0:PB15"),
                            cfg.replace("cycle_time: 0.0001","cycle_time: 0.00004"),
                            cfg+"[heater_bed]\nheater_pin: PA1\n"):
            with self.assertRaises(ValueError):f.verify_config(replacement)
    def test_command_allowlist(self):
        client=f.FanClient.__new__(f.FanClient)
        client._rpc=mock.Mock(return_value={})
        client.set_fan("hotend",1.)
        client._rpc.assert_called_once_with("gcode/script",{"script":"SET_FAN_SPEED FAN=bench_hotend SPEED=1.00"})
        for name,speed in (("hotend",1.01),("hotend",float("nan")),("controller",0.),("heater",1.)):
            with self.assertRaises(ValueError):client.set_fan(name,speed)
        with self.assertRaises(ValueError):client.request("gcode/script",{"script":"M104 S100"})
    def test_actual_duty(self):
        self.assertEqual(f.sample("hotend",1.,{"value":1.,"power":.5,"rpm":4000.}),4000.)
        with self.assertRaises(ValueError):f.sample("hotend",1.,{"value":1.,"power":1.,"rpm":4000})
        with self.assertRaises(ValueError):f.sample("hotend",1.,{"value":1.,"power":.5,"rpm":float("nan")})
        self.assertIsNone(f.sample("controller",1.,{"value":1.,"power":1.,"rpm":None}))
    def test_summary(self):
        steps={name:[{"requested":speed,"rpm_polls":[rpm]*3}
                     for speed,rpm in zip(f.LEVELS[name],(4000,3000,4100,0))]
               for name in ("part","hotend")}
        self.assertTrue(f.summarize(steps)["hotend"]["lower_speed_response_seen"])
    def test_expected_crc_reconnect(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);sock=root/"api.sock";sock.touch()
            log=root/"klippy.log";log.write_text("Attempting automated MCU 'mcu' restart: CRC mismatch\nAttempting MCU 'mcu' reset command\n")
            proc=mock.Mock();proc.pid=10;proc.poll.return_value=None
            bad=mock.Mock();bad.request.side_effect=BrokenPipeError()
            good=mock.Mock();good.request.return_value={"process_id":10,"config_file":str(root/"cfg"),"state":"ready"}
            record={}
            with mock.patch.object(f,"FanClient",side_effect=[bad,good]),mock.patch.object(f.time,"sleep"):
                self.assertIs(f.wait_ready(proc,sock,root/"cfg",log,record),good)
            self.assertEqual(record["native_crc_reconnects"],1)
            bad.close.assert_called_once()

if __name__=="__main__":
    unittest.main()
