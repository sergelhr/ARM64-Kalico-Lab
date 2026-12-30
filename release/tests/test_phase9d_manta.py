import configparser
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('phase9d_manta',ROOT/'full/phase9d_manta.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class TestMantaScope(unittest.TestCase):
    def test_only_two_sections_removed(self):
        source=(ROOT/'overlay/files/z-commissioning.cfg').read_bytes()
        new=m.manta_profile(source)
        before=configparser.RawConfigParser();before.read_string(source.decode())
        after=configparser.RawConfigParser();after.read_string(new.decode())
        self.assertEqual(set(before.sections())-set(after.sections()),
                         {'mcu toolboard_t0','temperature_sensor hotend_monitor'})
        self.assertEqual({s:dict(after[s]) for s in after.sections()},
                         {s:dict(before[s]) for s in after.sections()})
        self.assertEqual(m.BOARDS,('mcu',))
        self.assertEqual(m.SENSORS,('temperature_sensor bed_monitor',))
    def test_unexpected_section_rejected(self):
        source=(ROOT/'overlay/files/z-commissioning.cfg').read_bytes()
        with self.assertRaises(RuntimeError):
            m.manta_profile(source+b'\n[output_pin unexpected]\npin: PD14\n')
    def test_offline_settings(self):
        raw={'mcu':{'serial':'/dev/serial/by-id/'+m.SERIALS[0]},
             'board_pins manta':{'aliases':'z0_dir_pin=PD7,\n z1_dir_pin=PD3,\n z2_dir_pin=PC8,'}}
        for i,(step,_,ena,uart) in enumerate(m.PINS):
            n='stepper_z'+(str(i) if i else '')
            raw[n]={'step_pin':step,'dir_pin':'!z'+str(i)+'_dir_pin','enable_pin':ena,'microsteps':'64','rotation_distance':'4'}
            raw['tmc2209 '+n]={'uart_pin':uart,'run_current':'1.1','interpolate':'False'}
        with patch.object(Path,'resolve',lambda p,strict=False:p):
            self.assertEqual(len(m.offline_settings(raw)),3)
            raw['stepper_z1']['dir_pin']='z1_dir_pin'
            with self.assertRaises(RuntimeError):m.offline_settings(raw)
