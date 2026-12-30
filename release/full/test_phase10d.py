"""Offline homing tests; no Klippy instance, MCU, heater or motor is started."""
import configparser
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
import qualify
import ratos_homing_phase10d as runtime


class Command:
    def __init__(self, rig, params=None, raw=''):
        self.rig, self.params, self.raw = rig, params or {}, raw
    def get(self, k, default=None): return self.params.get(k, default)
    def get_command_parameters(self): return self.params
    def get_raw_command_parameters(self): return self.raw
    def error(self, msg): return ValueError(msg)
    def respond_info(self, msg): self.rig.events.append(('info', msg))
    def run_script(self, script):
        self.rig.events.append(('script', script))
        self.rig.absolute = True
        if self.rig.fail: raise ValueError('simulated calibration failure')


class Rig:
    def __init__(self, homed='xyz', z=2., absolute=True, hop=15., upper=400., axes='XYZ'):
        self.homed, self.z, self.absolute = homed, z, absolute
        self.upper, self.events, self.fail = upper, [], False
        self.move = SimpleNamespace(get_status=lambda now: {'absolute_coordinates': self.absolute},
            cmd_G90=lambda g: setattr(self, 'absolute', True), cmd_G91=lambda g: setattr(self,'absolute',False))
        self.tool = SimpleNamespace(get_kinematics=lambda: self, get_position=lambda: [0.,0.,self.z,0.],
            manual_move=self.manual_move, set_position=lambda *a, **k: self.forbidden())
        self.template = SimpleNamespace(create_template_context=lambda: {}, run_gcode=self.run_template)
        self.gcode = SimpleNamespace(register_command=lambda name, callback, **kw: self.native if callback is None else None)
        self.objects = {'toolhead': self.tool, 'gcode_move': self.move, 'gcode': self.gcode, 'beacon': object()}
        p = SimpleNamespace(lookup_object=lambda name, default=None: self.objects.get(name, default),
            load_object=lambda *a: SimpleNamespace(load_template=lambda *a: self.template),
            get_reactor=lambda: SimpleNamespace(monotonic=lambda: 0.),config_error=ValueError,command_error=ValueError)
        cfg = SimpleNamespace(get_printer=lambda:p, getfloat=lambda key,default,**kw: hop if key=='z_hop' else 15.,
            get=lambda key,default: axes)
        self.home = runtime.RatOSHoming(cfg)
    def get_status(self, now):
        return {'homed_axes':self.homed, 'axis_minimum':(0.,0.,-5.), 'axis_maximum':(400.,348.,self.upper)}
    def forbidden(self): raise AssertionError('must never manufacture homing')
    def manual_move(self, pos, speed):
        if 'z' not in self.homed: self.forbidden()
        self.events.append(('move',pos,speed)); self.z=pos[2]
    def native(self, gcmd): self.events.append(('native',gcmd.params))
    def run_template(self, gcmd, context):
        self.events.append(('template',context)); self.absolute=True
        if self.fail: raise ValueError('simulated homing failure')
        self.home.cmd_G28(gcmd)
    def g28(self, params=None): self.home.cmd_G28(Command(self,params))
    def hop(self): self.home.cmd_RATOS_Z_HOP(Command(self))


class Homing(unittest.TestCase):
    def test_unknown_z_real_homing_without_false_position(self):
        for axes in ({},{'X':''},{'Y':''},{'Z':''},{'X':'','Y':''}):
            for mode in (True,False):
                r=Rig(homed='xy',absolute=mode);r.g28(axes)
                self.assertEqual([x[0] for x in r.events],['info','template','native'])
                self.assertEqual(r.homed,'xy')
                self.assertEqual(r.absolute,mode)
                self.assertFalse(r.home.in_script)
    def test_unreferenced_z_clears_active_mesh_before_homing(self):
        for mode in (True,False):
            for hop in (0.,15.):
                r=Rig(homed='xy',absolute=mode,hop=hop)
                profile={'60C':object()}
                mesh=SimpleNamespace(z_mesh=object(),profiles=profile)
                def clear(value):
                    self.assertIsNone(value)
                    r.events.append(('clear',value))
                    mesh.z_mesh=value
                mesh.set_mesh=clear
                r.objects['bed_mesh']=mesh
                r.g28({'X':''})
                self.assertEqual(r.events[0],('clear',None))
                self.assertNotIn('move',[event[0] for event in r.events])
                self.assertEqual(r.homed,'xy')
                self.assertEqual(r.absolute,mode)
                self.assertIs(mesh.profiles,profile)
                self.assertIn('60C',profile)
                self.assertIsNone(mesh.z_mesh)
                # A second homing does not clear an already inactive mesh.
                r.events.clear();r.g28({'X':''})
                self.assertNotIn('clear',[event[0] for event in r.events])
    def test_referenced_z_preserves_active_mesh(self):
        r=Rig(homed='xyz')
        active=object()
        r.objects['bed_mesh']=SimpleNamespace(z_mesh=active,set_mesh=lambda *_:self.fail('Unexpected mesh clear'))
        r.g28({'X':''})
        self.assertIs(r.objects['bed_mesh'].z_mesh,active)
    def test_mesh_clear_failure_stops_homing(self):
        r=Rig(homed='xy',absolute=False)
        def fail(_): raise ValueError('simulated mesh clear error')
        r.objects['bed_mesh']=SimpleNamespace(z_mesh=object(),set_mesh=fail)
        with self.assertRaisesRegex(ValueError,'simulated mesh clear error'):r.g28()
        self.assertEqual(r.events,[])
        self.assertFalse(r.absolute)
        self.assertFalse(r.home.in_script)

    def test_unhomed_direct_hop_rejected(self):
        for mode in (True,False):
            r=Rig(homed='xy',absolute=mode)
            with self.assertRaisesRegex(ValueError,'referenced Z'): r.hop()
            self.assertEqual(r.events,[])
    def test_pre_hop_is_absolute_even_in_g91(self):
        r=Rig(absolute=False,z=2.);r.g28({'X':''})
        self.assertEqual(r.events[0],('move',[None,None,15.],15.))
        self.assertFalse(r.absolute)
        self.assertEqual(sum(e[0]=='native' for e in r.events),1)
    def test_absolute_minimum_and_relative_delta(self):
        r=Rig(z=1.);r.hop();r.hop();self.assertEqual(r.z,15.)
        self.assertEqual(len(r.events),1)
        r=Rig(z=30.);r.hop();self.assertEqual(r.events,[])
        r=Rig(z=30.,absolute=False);r.hop();self.assertEqual(r.z,45.)
        self.assertFalse(r.absolute)
    def test_limit_zero_nonfinite(self):
        for r in (Rig(z=399.,absolute=False),Rig(z=float('nan')),Rig(upper=10.)):
            with self.assertRaises(ValueError): r.hop()
            self.assertEqual(r.events,[])
        r=Rig(homed='',hop=0.);r.hop();self.assertEqual(r.events,[])
        with self.assertRaises(ValueError): Rig(hop=float('inf'))
    def test_failure_unwinds_mode_and_recursion(self):
        r=Rig(absolute=False);r.fail=True
        with self.assertRaisesRegex(ValueError,'simulated'):r.g28()
        self.assertFalse(r.home.in_script);self.assertFalse(r.absolute)
        r.fail=False;r.g28();self.assertEqual(sum(e[0]=='native' for e in r.events),1)
    def test_native_axes_not_overridden(self):
        r=Rig(axes='Z',absolute=False);r.g28({'X':''})
        self.assertEqual([x[0] for x in r.events],['move','native'])
        self.assertFalse(r.absolute)
    def test_contact_wrapper_preserves_mode_and_parameters_on_failure(self):
        for mode in (True,False):
            r=Rig(absolute=mode)
            cmd=Command(r,raw='_AUTOMATED=True')
            r.home.cmd_RATOS_BEACON_INITIAL_CALIBRATION(cmd)
            self.assertEqual(r.events[-1],('script','_RATOS_BEACON_INITIAL_CALIBRATION _AUTOMATED=True'))
            self.assertEqual(r.absolute,mode)
            r.fail=True
            with self.assertRaisesRegex(ValueError,'simulated'):r.home.cmd_RATOS_BEACON_INITIAL_CALIBRATION(cmd)
            self.assertEqual(r.absolute,mode)
            del r.objects['beacon']
            with self.assertRaisesRegex(ValueError,'not configured'):r.home.cmd_RATOS_BEACON_INITIAL_CALIBRATION(cmd)


class MacroPatch(unittest.TestCase):
    def cfg(self, beacon):
        c=configparser.RawConfigParser()
        c.read_string('''[ratos_homing]
z_hop: 15
[gcode_macro _Z_HOP]
gcode:
    {% set z_hop = printer.fastconfig.config.ratos_homing.z_hop|float %}
    {% set z_hop_speed = printer.fastconfig.config.ratos_homing.z_hop_speed|float * 60 %}
    G0 Z{z_hop} F{z_hop_speed}
[gcode_macro HOME_Z]
gcode:
    G28 Z
    _Z_HOP
''')
        if beacon:
            c.read_string('''[gcode_macro BEACON_INITIAL_CALIBRATION]
gcode:
    MAYBE_HOME X=True Y=True
    G90
    _MOVE_TO_SAFE_Z_HOME
    BEACON_AUTO_CALIBRATE SKIP_MULTIPOINT_PROBING=1
    _Z_HOP
''')
        return c
    def test_shared_profiles_and_exact_body_preservation(self):
        for beacon in (True,False):
            c=self.cfg(beacon);before=c['gcode_macro HOME_Z']['gcode']
            original=c['gcode_macro BEACON_INITIAL_CALIBRATION']['gcode'] if beacon else None
            qualify.patch_homing_macros(c)
            self.assertEqual(c['gcode_macro _Z_HOP']['gcode'],'RATOS_Z_HOP')
            self.assertEqual(c['gcode_macro HOME_Z']['gcode'],before)
            self.assertEqual(c['ratos_homing']['z_hop'],'15')
            if beacon:
                self.assertEqual(c['gcode_macro _RATOS_BEACON_INITIAL_CALIBRATION']['gcode'],original)
            else:self.assertFalse(c.has_section('gcode_macro _RATOS_BEACON_INITIAL_CALIBRATION'))
    def test_unknown_custom_macro_refused_before_mutation(self):
        c=self.cfg(True);c['gcode_macro _Z_HOP']['gcode']='G1 Z10'
        with self.assertRaises(ValueError):qualify.patch_homing_macros(c)
        self.assertEqual(c['gcode_macro _Z_HOP']['gcode'],'G1 Z10')
    def test_pinned_runtime_hash(self):
        from apply.worker import PHASE10D_HOMING_SHA
        self.assertEqual(qualify.sha(Path(runtime.__file__).read_bytes()),PHASE10D_HOMING_SHA)
        self.assertEqual(PHASE10D_HOMING_SHA,qualify.PHASE10D_HOMING_SHA)
    @unittest.skipUnless(os.environ.get('RATOS_CONFIG_SOURCE'),'Pinned source available during image validation')
    def test_actual_ratOS_macros(self):
        root=Path(os.environ['RATOS_CONFIG_SOURCE'])
        # Read the two pinned source templates without resolving unrelated includes.
        for beacon in (False,True):
            c=configparser.RawConfigParser(strict=False,inline_comment_prefixes=('#',';'))
            c.read(root/'homing.cfg')
            if beacon:c.read(root/'z-probe/beacon.cfg')
            qualify.patch_homing_macros(c)
            self.assertEqual(c['gcode_macro _Z_HOP']['gcode'],'RATOS_Z_HOP')
            if beacon:self.assertIn('BEACON_AUTO_CALIBRATE SKIP_MULTIPOINT_PROBING=1',c['gcode_macro _RATOS_BEACON_INITIAL_CALIBRATION']['gcode'])

if __name__=='__main__':unittest.main()
