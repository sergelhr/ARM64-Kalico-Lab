import configparser
import pathlib
import sys
import unittest

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"phase10"))
from xy_review import inspect, PINS

def fixture():
    c=configparser.RawConfigParser(interpolation=None)
    c["printer"]={"kinematics":"hybrid_corexy","invert_kinematics":"True"}
    c["force_move"]={"enable_force_move":"False"}
    mapping=[]
    for name,pins in PINS.items():
        fields={}
        for key,pin in zip(("step_pin","dir_pin","enable_pin","uart_pin"),pins):
            alias=name+"_"+key
            mapping.append(alias+"="+pin.lstrip("!"))
            fields[key]=("!" if pin.startswith("!") else "")+alias
        uart=fields.pop("uart_pin")
        c[name]={**fields,"microsteps":"64","rotation_distance":"40"}
        c["tmc2209 "+name]={"uart_pin":uart,"run_current":"1.1"}
    c["board_pins manta"]={"mcu":"mcu","aliases":",".join(mapping)}
    return c

class NativeXY(unittest.TestCase):
    def test_native_axes_and_aliases(self):
        r=inspect(fixture())
        self.assertTrue(r["all_native_xy_checks_passed"])
        self.assertEqual(set(r["motors"]),set(PINS))
        self.assertFalse(r["force_move_enabled"])
        self.assertFalse(r["operational"])
        self.assertFalse(r["physical_direction_tested"])
    def test_missing_and_wrong_polarity(self):
        c=fixture()
        c.remove_section("stepper_x1")
        self.assertFalse(inspect(c)["all_native_xy_checks_passed"])
        c=fixture()
        c["stepper_y"]["dir_pin"]="stepper_y_dir_pin"
        self.assertFalse(inspect(c)["all_native_xy_checks_passed"])
    def test_bad_rotation_distance_and_current(self):
        c=fixture()
        c["stepper_x"]["rotation_distance"]="nan"
        self.assertFalse(inspect(c)["all_native_xy_checks_passed"])
        c=fixture()
        c["tmc2209 stepper_x"]["run_current"]="2"
        self.assertFalse(inspect(c)["all_native_xy_checks_passed"])
    def test_wrong_kinematics_and_force_move(self):
        c=fixture()
        c["printer"]["kinematics"]="corexy"
        self.assertFalse(inspect(c)["all_native_xy_checks_passed"])
        c=fixture()
        c["force_move"]["enable_force_move"]="True"
        self.assertTrue(inspect(c)["force_move_enabled"])

if __name__=="__main__": unittest.main()
