import configparser
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import check_switch as c

class SwitchTests(unittest.TestCase):
    def test_candidate_pin(self):
        cfg=configparser.RawConfigParser()
        cfg.read_string("[stepper_x]\nendstop_pin: toolboard_t0:PA2\n[stepper_y]\nendstop_pin: PF3\n")
        for axis in ("x","y"):
            self.assertEqual(c.selected_pin(cfg,axis),c.PINS[axis])
        cfg.set("stepper_y","endstop_pin","^PF3")
        with self.assertRaises(ValueError):c.selected_pin(cfg,"y")
    def test_render_no_outputs(self):
        for axis,pin in c.PINS.items():
            text=c.render(axis,pin,{s:c.h.BY_ID[s] for s in c.BOARDS})
            c.check_config(text,axis)
            for alter in (text.replace("press_gcode:","press_gcode: M104 S100"),
                          text+"[fan]\npin: PA3\n",text.replace("pin: "+pin,"pin: PD14")):
                with self.assertRaises(ValueError):c.check_config(alter,axis)
    def test_switch_cycles(self):
        for released,pressed in (("RELEASED","PRESSED"),("PRESSED","RELEASED")):
            phases=[[state]*5 for state in (released,pressed,released,pressed,released)]
            result=c.evaluate(phases)
            self.assertEqual(result["physical_pressed_native_state"],pressed)
            self.assertEqual(result["generated_polarity_matches_pressed"],pressed=="PRESSED")
        with self.assertRaises(ValueError):c.evaluate([["RELEASED"]*5]*5)
        with self.assertRaises(ValueError):c.evaluate([["PRESSED","RELEASED"]*2+["PRESSED"]]*5)
    def test_native_status(self):
        d={"mcu":{"app":"Kalico","mcu_version":c.VERSION,"mcu_constants":{"MCU":"stm32h723xx"}},
           "mcu toolboard_t0":{"app":"Kalico","mcu_version":c.VERSION,"mcu_constants":{"MCU":"stm32f072xb"}},
           "gcode_button bench_x":{"state":"PRESSED"}}
        self.assertEqual(c.validate_switch(d,"x"),"PRESSED")
        d["mcu toolboard_t0"]["mcu_version"]="wrong"
        with self.assertRaises(ValueError):c.validate_switch(d,"x")
if __name__=="__main__":
    unittest.main()
