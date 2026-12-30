"""Exercise the actual pinned Kalico parser and SAVE_CONFIG in a temp dir.

No MCU, gcode dispatch, service, network or real printer configuration.
Run with KALICO_NATIVE_PATH=/home/pi/klipper and klippy-env Python.
"""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import worker as w


@unittest.skipUnless(os.environ.get('KALICO_NATIVE_PATH'),'Native Kalico source not available')
class NativeSave(unittest.TestCase):
    def test_save_reload_and_save_again_without_touching_generated(self):
        sys.path.insert(0,os.environ['KALICO_NATIVE_PATH'])
        from klippy import configfile as native
        flat=b'''[mcu]
serial: /dev/example
[extruder]
heater_pin: PB9
sensor_type: PT1000
max_temp: 350
rotation_distance: 4.69
control: pid
pid_kp: 28.413
pid_ki: 1.334
pid_kd: 151.300
[heater_bed]
heater_pin: PB1
control: pid
pid_kp: 22.2
pid_ki: 1.08
pid_kd: 114
[beacon]
serial: /dev/example-beacon
[input_shaper]
shaper_freq_x: 39
[stepper_z]
position_endstop: 0.1
step_pin: PG9
'''
        original='[include RatOS.cfg]\n[extruder]\nrotation_distance: 4.69\n'
        generated,personal=w.split_live_config(flat,original)
        with tempfile.TemporaryDirectory() as t:
            path=Path(t);root=path/'printer.cfg';include=path/'RatOS.cfg';baseline=path/'baseline.cfg'
            root.write_bytes(personal);include.write_bytes(generated);baseline.write_bytes(flat)
            def dummy(filename):
                gcode=SimpleNamespace(ready_gcode_handlers={'SAVE_CONFIG':None},error=ValueError,
                                      respond_info=lambda *a:None,request_restart=lambda *a:self.fail('Unexpected restart'))
                return SimpleNamespace(lookup_object=lambda name:gcode,get_start_args=lambda:{'config_file':str(filename)})
            def parse(cfg):
                return {s:dict(cfg.fileconfig.items(s,raw=True)) for s in cfg.fileconfig.sections()}
            base=native.PrinterConfig(dummy(baseline));first=native.PrinterConfig(dummy(root))
            self.assertEqual(parse(base.read_main_config()),parse(first.read_main_config()))
            profiles={'extruder':{'pid_version':'1','pid_target':'220.00','pid_tolerance':'0.0200','control':'pid',
                                  'pid_kp':'26.569','pid_ki':'7.591','pid_kd':'23.248'},
                      'heater_bed':{'pid_version':'1','pid_target':'80.00','pid_tolerance':'0.0200','control':'pid',
                                   'pid_kp':'66.115','pid_ki':'2.548','pid_kd':'428.922'},
                      'input_shaper':{'shaper_freq_x':'42'},'stepper_z':{'position_endstop':'0.2'},
                      'beacon model default':{'model_offset':'0.02000'}}
            with patch.object(native,'get_danger_options',return_value=SimpleNamespace(autosave_includes=False)):
                for sec,opts in profiles.items():
                    for key,val in opts.items():first.set(sec,key,val)
                first.cmd_SAVE_CONFIG(SimpleNamespace(get_int=lambda *a,**kw:0))
                self.assertEqual(include.read_bytes(),generated)
                second=native.PrinterConfig(dummy(root));cfg=second.read_main_config().fileconfig
                for sec,opts in profiles.items():
                    for key,val in opts.items():self.assertEqual(cfg.get(sec,key,raw=True),val)
                self.assertEqual(cfg.get('extruder','heater_pin'),'PB9')
                self.assertEqual(cfg.get('extruder','max_temp'),'350')
                second.set('extruder','pid_kp','27.000')
                second.cmd_SAVE_CONFIG(SimpleNamespace(get_int=lambda *a,**kw:0))
                third=native.PrinterConfig(dummy(root)).read_main_config().fileconfig
                self.assertEqual(third.get('extruder','pid_kp'),'27.000')
                self.assertEqual(third.get('heater_bed','pid_kd'),'428.922')
                self.assertEqual(include.read_bytes(),generated)


if __name__=='__main__':unittest.main()
