import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
import migrate10d as m


def fixture(old):
    g='''[printer]
kinematics: hybrid_corexy
invert_kinematics: True
[mcu]
serial: /dev/serial/by-id/btt-manta-m8p-20
[mcu toolboard_t0]
serial: /dev/serial/by-id/ldo-orbitool-o2s-t0
[beacon]
serial: /dev/serial/by-id/Beacon-RevH
[board_pins manta]
aliases: y_dir_pin=PE1, y1_dir_pin=PB3
[ratos_homing]
z_hop: '''+('0' if old else '15')+'''
[gcode_macro _Z_HOP]
gcode:
    '''+('G0 Z0' if old else 'RATOS_Z_HOP')+'''
[bed_mesh]
mesh_min: 20,30
mesh_max: 365,360
[z_tilt]
points:
    60,60
    235,370
    360,60
[heater_bed]
heater_pin: PA1
sensor_pin: PA2
sensor_type: Generic 3950
[heater_fan toolhead_cooling_fan]
pin: !toolboard_t0:PB15
tachometer_pin: ^toolboard_t0:PB12
max_power: 0.5
cycle_time: 0.0001
[extruder]
heater_pin: toolboard_t0:PB9
sensor_pin: toolboard_t0:PA1
sensor_type: PT1000
pullup_resistor: 2200
nozzle_diameter: 0.4
'''
    for i,sec in enumerate(m.MOTORS):
        g+=f'[{sec}]\n'
        d='!y_dir_pin' if sec=='stepper_y' else 'y1_dir_pin' if sec=='stepper_y1' else f'PZ{i}'
        g+=f'step_pin: P{i}\ndir_pin: {d}\nenable_pin: !PE{i}\nmicrosteps: 64\nrotation_distance: 40\n'
        if sec in ('stepper_x','stepper_y','stepper_z'):g+='position_min: -5\nposition_max: 400\n'
    # Fixture extruder must contain both motion and heater fields (above).
    p='''[include RatOS.cfg]
[extruder]
control: pid
pid_kp: 28.413
pid_ki: 1.334
pid_kd: 151.300
[heater_bed]
control: pid
pid_kp: 22.2
pid_ki: 1.08
pid_kd: 114
'''
    if old:
        p='''[include RatOS.cfg]
[stepper_y]
dir_pin: y_dir_pin
position_max: 348
[stepper_y1]
dir_pin: !y1_dir_pin
[z_tilt]
points:
    60,60
    235,330
    360,60
[bed_mesh]
mesh_max: 365,345
[heater_fan toolhead_cooling_fan]
max_power: 0.5
[gcode_macro _Z_HOP]
gcode: G0 Z0
[output_pin printer_power]
pin: PD14
#*# <---------------------- SAVE_CONFIG ---------------------->
#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.
#*#
#*# [extruder]
#*# control = pid
#*# pid_kp = 26.569
#*# pid_ki = 7.591
#*# pid_kd = 23.248
#*# [heater_bed]
#*# control = pid
#*# pid_kp = 66.115
#*# pid_ki = 2.548
#*# pid_kd = 428.922
#*# [beacon model default]
#*# model_coef = 1.0, 0.1, 0.2
#*# model_domain = 1.0, 2.0
#*# model_range = 0.1, 5.0
#*# model_temp = 20.0
#*# model_offset = 0.0
#*# [bed_mesh 60C]
#*# version = 1
#*# mesh_x_pps = 2
#*# mesh_y_pps = 2
#*# tension = 0.2
#*# ratos_mesh_version = 1
#*# points = 0.01, 0.02
#*#     0.03, 0.04
#*# x_count = 2
#*# y_count = 2
#*# min_x = 20
#*# max_x = 365
#*# min_y = 30
#*# max_y = 345
#*# algo = bicubic
#*# ratos_bed_temp = 60.0
#*# ratos_mesh_kind = measured
#*# ratos_beacon_probe_method = proximity
'''
    return {'RatOS.cfg':g.encode(),'printer.cfg':p.encode()}


class Migration(unittest.TestCase):
    def test_restore_old_calibration_and_limits_not_macros(self):
        old,new=fixture(True),fixture(False)
        out,report=m.migrate(old,new)
        _,_,full=m.flatten({'RatOS.cfg':new['RatOS.cfg'],'printer.cfg':out})
        for sec,option,value in [('stepper_y','dir_pin','y_dir_pin'),('stepper_y1','dir_pin','!y1_dir_pin'),('stepper_y','position_max','348'),('bed_mesh','mesh_max','365,345'),('extruder','pid_kp','26.569'),('heater_bed','pid_kd','428.922'),('beacon model default','model_temp','20.0'),('bed_mesh 60C','ratos_bed_temp','60.0'),('ratos_homing','z_hop','15'),('gcode_macro _Z_HOP','gcode','RATOS_Z_HOP')]:
            self.assertEqual(full.get(sec,option).strip(),value)
        self.assertIn('235,330',full.get('z_tilt','points'))
        self.assertFalse(full.has_section('output_pin printer_power'))
        self.assertEqual(report['review_required'],[])
    def test_canonical_autosave_and_metadata_roundtrip(self):
        old=fixture(True)
        old['printer.cfg']=old['printer.cfg'].replace(b'#*# [bed_mesh 60C]',b'\n#*# [bed_mesh 60C]').replace(b'#*# ratos_bed_temp = 60.0',b'#*# ratos_bed_temp = 60.0\n#*# ratos_chamber_temp = 25.0\n#*# ratos_proximity_mesh_bounds = (20,30,365,345)\n#*# ratos_notes = saved calibration')
        out,report=m.migrate(old,fixture(False))
        self.assertEqual(report['review_required'],[])
        main,auto=m.split_save(out)
        self.assertNotIn('[bed_mesh 60C]',main)
        self.assertNotIn('[beacon model default]',main)
        self.assertTrue(all(line.startswith('#*#') for line in out.decode().split(m.HEADER)[1].splitlines()[1:]))
        self.assertIn('ratos_mesh_version = 1',auto)
        self.assertIn('ratos_beacon_probe_method = proximity',auto)
        self.assertIn('ratos_chamber_temp = 25.0',auto)
        self.assertIn('ratos_notes = saved calibration',auto)
        self.assertIn('(20,30,365,345)',auto)

    def test_no_invented_metadata(self):
        old=fixture(True)
        old['printer.cfg']=old['printer.cfg'].replace(b'#*# ratos_mesh_version = 1\n',b'')
        out,report=m.migrate(old,fixture(False))
        self.assertNotIn(b'[bed_mesh 60C]',out)
        self.assertTrue(any('Missing RatOS Beacon metadata' in r['reason'] for r in report['review_required']))

    @unittest.skipUnless(os.environ.get('KALICO_NATIVE_PATH'), 'Native Kalico source not available')
    def test_native_reads_canonical_autosave(self):
        new=fixture(False)
        out,_=m.migrate(fixture(True),new)
        previous=m.RUNTIME
        try:
            m.RUNTIME=Path(os.environ['KALICO_NATIVE_PATH'])
            cfg=m.native_parse({'RatOS.cfg':new['RatOS.cfg'],'printer.cfg':out})
            self.assertEqual(cfg['bed_mesh 60C']['ratos_mesh_version'],'1')
            self.assertEqual(cfg['bed_mesh 60C']['ratos_beacon_probe_method'],'proximity')
            self.assertEqual(cfg['beacon model default']['model_temp'],'20.0')
        finally:
            m.RUNTIME=previous

    def test_native_regular_precedence(self):
        old=fixture(True);old['printer.cfg']=old['printer.cfg'].replace(b'#*# <---',b'[extruder]\npid_kp: 30\n#*# <---',1)
        _,_,cfg=m.flatten(old);self.assertEqual(cfg.get('extruder','pid_kp'),'30')
    def test_changed_mcu_rejected(self):
        old=fixture(True);old['RatOS.cfg']=old['RatOS.cfg'].replace(b'ldo-orbitool-o2s-t0',b'other-board')
        with self.assertRaisesRegex(ValueError,'USB identity'):m.migrate(old,fixture(False))
    def test_changed_physical_direction_pin_rejected(self):
        old=fixture(True);old['printer.cfg']=old['printer.cfg'].replace(b'dir_pin: y_dir_pin',b'dir_pin: PB9')
        with self.assertRaisesRegex(ValueError,'Motor wiring'):m.migrate(old,fixture(False))
    def test_fan_power_not_increased(self):
        old=fixture(True);old['printer.cfg']=old['printer.cfg'].replace(b'max_power: 0.5',b'max_power: 1.0')
        new=fixture(False);out,r=m.migrate(old,new)
        self.assertTrue(any(x['option']=='max_power' for x in r['review_required']))
        self.assertNotIn(b'max_power = 1.0',out)
    def test_conflicting_calibration_not_copied(self):
        new=fixture(False);new['RatOS.cfg']+=b'\n[heater_bed]\npid_kp: 22.2\n'
        out,r=m.migrate(fixture(True),new)
        self.assertNotIn(b'66.115',out);self.assertTrue(any(x['option']=='pid_kp' for x in r['review_required']))
    def test_external_include_and_symlink_archive_rejected(self):
        old=fixture(True);old['printer.cfg']=b'[include /etc/passwd]\n'+old['printer.cfg']
        with self.assertRaisesRegex(ValueError,'single include'):m.flatten(old)
        with tempfile.TemporaryDirectory() as t:
            archive=Path(t)/'fixture.tar.gz'
            with tarfile.open(archive,'w:gz') as f:
                for name,data in fixture(True).items():
                    item=tarfile.TarInfo('config/'+name);item.size=len(data);f.addfile(item,io.BytesIO(data))
            self.assertEqual(m.source_files(archive),fixture(True))
            with tarfile.open(archive,'w:gz') as f:
                item=tarfile.TarInfo('config/printer.cfg');item.type=tarfile.SYMTYPE;item.linkname='/etc/passwd';f.addfile(item)
            with self.assertRaisesRegex(ValueError,'invalid archive'):m.source_files(archive)


if __name__=='__main__':unittest.main()
