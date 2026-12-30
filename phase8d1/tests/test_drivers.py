import configparser
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import review_drivers as d


def cfg():
    result=configparser.RawConfigParser()
    for name,pins in d.PINS.items():
        kind="tmc2240" if name=="extruder" else "tmc2209"
        result.read_dict({name:{"step_pin":pins[1],"dir_pin":pins[2],"enable_pin":pins[3],"microsteps":"64"},
                          kind+" "+name:{"uart_pin":pins[0],"run_current":".707" if name=="extruder" else "1.1",
                                        **({"rref":"12000"} if name=="extruder" else {"sense_resistor":".11"})}})
    return result


def filament_report(strict):
    rows=[{"instruction":label,"samples":[d.s.expected(p,u)]*12} for label,p,u in d.s.STEPS]
    if not strict:rows[1]["samples"]=[d.s.expected(False,False)]*12;rows[2]["samples"][0]=d.s.expected(False,False)
    return {"stage":"phase8c3-smart-sensor-input-review","phase8b_sha256":"cold","phase8c2_sha256":"fans",
            "pins":d.s.PINS,"input_test_passed":strict,"status_polls":rows,
            **{flag:False for flag in ("runout_macros_tested","tangle_detection_tested","heaters_or_motors_configured",
               "fan_control_enabled","relay_or_ups_configured","printer_config_activated","operational")}}


class DriverTests(unittest.TestCase):
    def test_inventory(self):
        rows=d.derive(cfg())
        self.assertEqual(len(rows),8)
        self.assertEqual(rows["extruder"]["expected_ioin_version"],0x40)
        self.assertEqual(rows["stepper_x"]["expected_ioin_version"],0x21)
    def test_unexpected_uart(self):
        config=cfg();config.set("tmc2209 stepper_x","uart_address","1")
        with self.assertRaises(ValueError):d.derive(config)
        config=cfg();config.set("tmc2240 extruder","uart_pin","toolboard_t0:PC12")
        with self.assertRaises(ValueError):d.derive(config)
    def test_no_pin_conflict(self):
        config=cfg();config.read_dict({"output_pin accidental":{"pin":"PC13"}})
        with self.assertRaises(ValueError):d.derive(config)
    def test_preserve_partial(self):
        for strict in (True,False):
            r=d.filament_evidence(json.dumps(filament_report(strict)),"cold","fans")
            self.assertEqual(r["strict_sequence_passed"],strict)
            self.assertTrue(r["functional_input_transitions_observed"])
    def test_reject_false_claim(self):
        r=filament_report(False);r["input_test_passed"]=True
        with self.assertRaises(ValueError):d.filament_evidence(json.dumps(r),"cold","fans")
        r=filament_report(False);r["status_polls"][4]["samples"]=[d.s.expected(True,False)]*12
        with self.assertRaises(ValueError):d.filament_evidence(json.dumps(r),"cold","fans")
    def test_frames(self):
        m=d.READ_REGISTERS["tmc2209"]
        self.assertEqual(m["IOIN"],6)
        body=bytes((0xf5,0,m["IOIN"]))
        fake=d.FakeQuery(m,0x21)
        response=fake.send([19,d.serial_frame(body+bytes((d.crc8(body),))),10])
        self.assertEqual(len(response["read"]),10)
        with self.assertRaises(ValueError):fake.send([19,b"\x00"*10,0])
        with self.assertRaises(ValueError):fake.send([19,b"\x00"*5,10])


if __name__=="__main__":unittest.main()
