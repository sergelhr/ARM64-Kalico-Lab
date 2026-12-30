import argparse
import configparser
import json
from pathlib import Path
import sys
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import check_filament as t


def candidate():
    cfg=configparser.RawConfigParser()
    for name,(s,k) in t.SOURCES.items():
        cfg.add_section(s);cfg.set(s,k,t.PINS[name])
        cfg.set(s,"press_gcode","M104 S200")
    return cfg


def rows():
    return [{"instruction":label,"samples":[t.expected(p,u)]*12} for label,p,u in t.STEPS]


class Review(unittest.TestCase):
    def test_action_window(self):
        for value in ("7","20","30"):
            self.assertEqual(t.action_window(value),int(value))
        for value in ("6","31","-1"):
            with self.assertRaises(argparse.ArgumentTypeError):t.action_window(value)
    def test_exact_input_only(self):
        text=t.derive(candidate(),{s:t.h.BY_ID[s] for s in t.b.BOARDS})
        t.verify_config(text)
        self.assertNotIn("M104",text)
        for bad in (text.replace("PA8","PA7"),text.replace("^toolboard_t0:PA9","^!toolboard_t0:PA9"),
                    text.replace("press_gcode: ","press_gcode: M104 S200"),text+"[fan]\npin: PA1\n"):
            with self.assertRaises(ValueError):t.verify_config(bad)
    def test_candidate_exact_polarity(self):
        cfg=candidate();s,k=t.SOURCES["filament"];cfg.set(s,k,"^!toolboard_t0:PA8")
        with self.assertRaises(ValueError):t.derive(cfg,{s:t.h.BY_ID[s] for s in t.b.BOARDS})
    def test_sequence_and_pulse(self):
        r=rows()
        self.assertTrue(t.evaluate(r)["both_inputs_independent_in_test"])
        r[2]["samples"]=[t.expected(True,True)]+[t.expected(True,False)]*11
        self.assertTrue(t.evaluate(r)["unload_button_transitions_passed"])
        r[2]["samples"]=[t.expected(True,False)]*12
        with self.assertRaises(ValueError):t.evaluate(r)
    def test_coupled_and_wrong_polarity(self):
        r=rows();r[2]["samples"]=[t.expected(False,True)]*12
        with self.assertRaises(ValueError):t.evaluate(r)
        r=rows();r[1]["samples"]=[t.expected(True,True)]+r[1]["samples"][1:]
        with self.assertRaises(ValueError):t.evaluate(r)
        r=rows();r[0]["samples"]=[t.expected(True,False)]*12
        with self.assertRaises(ValueError):t.evaluate(r)
    def test_no_mutations(self):
        client=t.InputClient.__new__(t.InputClient)
        for action in (lambda:client.set_fan("hotend",1.),lambda:client._rpc("gcode/script",{})):
            with self.assertRaises(ValueError):action()
    def test_fan_evidence(self):
        report={"stage":"phase8c2-fan-observation","phase8b_sha256":"prior","fan_sweep_completed":True,
                "hotend_max_power":.5,"hotend_cycle_time":.0001,"hotend_fault_duty":0,
                **{flag:False for flag in ("heaters_or_motors_configured","relay_or_ups_configured","printer_config_activated","operational")}}
        report["steps"]={name:[{"requested":speed,"expected_duty":speed*float(t.f.FANS[name]["max_power"]),
                              "rpm_polls":[rpm]*3} for speed,rpm in zip(t.f.LEVELS[name],(6400,5400,6500,0))]
                         for name in ("part","hotend")}
        report["fan_observations"]=t.f.summarize(report["steps"])
        t.verify_fan(json.dumps(report),"prior")
        report["fan_sweep_completed"]=False
        with self.assertRaises(ValueError):t.verify_fan(json.dumps(report),"prior")


if __name__=="__main__":unittest.main()
