import configparser
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import prepare_cold_bench as b

class Phase8(unittest.TestCase):
    def config(self):
        c=configparser.RawConfigParser()
        c.read_string("""[board_pins manta]
aliases: bed_sensor=PB1
[heater_bed]
sensor_pin: bed_sensor
sensor_type: Generic 3950
heater_pin: PA0
[extruder]
sensor_pin: toolboard_t0:PA1
sensor_type: PT1000
pullup_resistor: 2200
heater_pin: toolboard_t0:PB9
[output_pin printer_power]
pin: PD14
""")
        return c
    def test_exact_input_pins_and_no_outputs(self):
        s,t=b.derive(self.config())
        self.assertEqual(s["bed"]["sensor_pin"],"PB1")
        self.assertEqual(s["hotend"]["sensor_pin"],"toolboard_t0:PA1")
        self.assertNotIn("heater_pin",t)
        self.assertNotIn("PD14",t)
        self.assertNotIn("/dev/serial",t)
        self.assertIn("kinematics: none",t)
        for modification in ("[output_pin power]\npin: PD14\n",
                             "[include RatOS.cfg]\n","[stepper_x]\nstep_pin: PA2\n"):
            with self.assertRaises(ValueError):b.verify_inert(t+modification,s)
        with self.assertRaises(ValueError):b.verify_inert(t.replace("PB1","PB9"),s)
        with self.assertRaises(ValueError):b.verify_inert(t.replace("/dev/ratos-phase8-inactive-manta","/dev/ttyACM0"),s)
        with self.assertRaises(ValueError):b.verify_inert(t.replace("max_temp: 60","max_temp: 350"),s)

    def test_reject_sensor_changes(self):
        for section,key,value in (("heater_bed","sensor_pin","PA0"),
                                  ("extruder","pullup_resistor","4700"),
                                  ("extruder","sensor_type","Generic 3950"),
                                  ("heater_bed","inline_resistor","100")):
            cfg=self.config()
            cfg.set(section,key,value)
            with self.assertRaises(ValueError):b.derive(cfg)

    def test_verify_prior(self):
        candidate=b"candidate"
        audit=b"audit"
        inc={"RatOS.cfg":"abc"}
        prior={"stage":"phase7j-power-and-runtime-preflight","candidate_sha256":b.i.sha(candidate),
               "phase7i_audit_sha256":b.i.sha(audit),"include_sha256":inc,"native_parser":True,
               "all_reference_checks_match":True,"reference_checks":66,
               "ps_on_review":{"unassigned_in_review":True},
               "power_review":{"automatic_power_cut_authorized":False},
               "hardware_tested":False,"full_runtime_tested":False,"operational":False,
               "printer_config_activated":False,"activation_authorized":False}
        b.verify_prior(prior,candidate,audit,inc)
        with self.assertRaises(ValueError):b.verify_prior(prior,b"other",audit,inc)
        with self.assertRaises(ValueError):b.verify_prior(prior,candidate,audit,{})
        prior["activation_authorized"]=True
        with self.assertRaises(ValueError):b.verify_prior(prior,candidate,audit,inc)
    def test_power_never_enabled(self):
        for k in ("automatic_cutoff_enabled","automatic_restart_enabled","power_loss_resume_enabled",
                  "installed_binary_and_timers_verified","ups_hold_up_time_verified"):
            self.assertIs(b.POWER[k],False)

if __name__=="__main__":
    unittest.main()
