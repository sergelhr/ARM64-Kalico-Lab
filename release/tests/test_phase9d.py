import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('phase9d_z',Path(__file__).resolve().parents[1]/'full/phase9d_z.py')
z=importlib.util.module_from_spec(spec);spec.loader.exec_module(z)

class TestPreflight(unittest.TestCase):
    def config(self):
        raw={'board_pins manta':{'aliases':'z0_dir_pin=PD7,\n z1_dir_pin=PD3,\n z2_dir_pin=PC8,'}}
        settings={}
        for i,(step,_,ena,uart) in enumerate(z.PINS):
            n='stepper_z'+(str(i) if i else '')
            settings[n]={'step_pin':step,'dir_pin':'!z'+str(i)+'_dir_pin','enable_pin':ena,'microsteps':64,'full_steps_per_rotation':200,'rotation_distance':4,'gear_ratio':[]}
            settings['tmc2209 '+n]={'uart_pin':uart,'run_current':1.1,'hold_current':2,'sense_resistor':.11,'uart_address':0,'stealthchop_threshold':0,'interpolate':False}
        return raw,settings
    def test_exact(self):
        raw,s=self.config()
        self.assertEqual(len(z.compare_config(raw,s)),3)
    def test_direction(self):
        raw,s=self.config();s['stepper_z1']['dir_pin']='z1_dir_pin'
        with self.assertRaises(RuntimeError):z.compare_config(raw,s)
    def test_current(self):
        raw,s=self.config();s['tmc2209 stepper_z']['run_current']=1.5
        with self.assertRaises(RuntimeError):z.compare_config(raw,s)
    def test_gearing(self):
        raw,s=self.config();s['stepper_z2']['gear_ratio']=[[2,1]]
        with self.assertRaises(RuntimeError):z.compare_config(raw,s)
    def test_no_arbitrary_gcode(self):
        with self.assertRaises(RuntimeError):z.Client('/nonexistent').cmd('G28')
