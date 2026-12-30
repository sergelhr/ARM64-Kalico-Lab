import ast
import importlib.util
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('phase9d_repeat',ROOT/'full/phase9d_repeat.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class TestRepeat(unittest.TestCase):
    def row(self,pos,steps):
        return {'ratos_z_jog':{'solver_mm':dict.fromkeys(m.NAMES,pos),
                               'scheduled_steps':dict.fromkeys(m.NAMES,steps)}}
    def test_native_step_expectation(self):
        for i in range(3):
            m.check_step_delta(self.row(i*.15,i*480),self.row((i+1)*.15,(i+1)*480),.15)
    def test_one_driver_not_moving(self):
        a,b=self.row(0,0),self.row(.15,480)
        b['ratos_z_jog']['scheduled_steps'][m.NAMES[1]]=0
        with self.assertRaises(RuntimeError):m.check_step_delta(a,b,.15)
    def test_private_speed_patch(self):
        ast.parse(m.ENTRY)
        self.assertIn('z.SPEED=0.1',m.ENTRY)
        self.assertIn('get_commanded_position()',m.ENTRY)
    def test_no_larger_gcode(self):
        with self.assertRaises(RuntimeError):m.Client('/nonexistent').cmd('RATOS_Z_JOG DISTANCE=1')
