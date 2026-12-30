import configparser
import importlib.util
import pathlib
import sys
import types
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
FILES=ROOT/"overlay/files"


def module():
    package=types.ModuleType("klippy")
    package.stepper=types.SimpleNamespace()
    extras=types.ModuleType("klippy.extras")
    extras.__path__=[]
    extras.force_move=types.SimpleNamespace(calc_move_time=lambda distance, speed, accel:(1 if distance>0 else -1, .1, .2, speed))
    sys.modules["klippy"]=package
    sys.modules["klippy.extras"]=extras
    spec=importlib.util.spec_from_file_location("klippy.extras.ratos_z_jog",FILES/"ratos_z_jog.py")
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

m=module()


class ReleaseTests(unittest.TestCase):
    def test_limits(self):
        q=m.JogLimits()
        for bad in (0, .04, .251, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError): q.target(bad)
        self.assertAlmostEqual(q.target(.1),.1)
        q.offset=.4
        with self.assertRaises(ValueError): q.target(.2)
        q.offset=0
        q.total=1.9
        with self.assertRaises(ValueError): q.target(.2)

    def test_configuration_scope(self):
        c=configparser.RawConfigParser(strict=True)
        c.read(FILES/"z-commissioning.cfg")
        allowed={"mcu","mcu toolboard_t0","printer","force_move","idle_timeout",
                 "temperature_sensor bed_monitor","temperature_sensor hotend_monitor","ratos_z_jog"}
        expected=[("PG9","!PD7","!PG11","PG10"),("PD4","!PD3","!PD6","PD5"),("PC7","!PC8","!PD2","PC6")]
        for n,pins in zip(m.NAMES,expected):
            allowed.update({n,"tmc2209 "+n})
            self.assertEqual(tuple(c[n][k] for k in ("step_pin","dir_pin","enable_pin"))+(c["tmc2209 "+n]["uart_pin"],),pins)
            self.assertEqual(c[n].getint("microsteps"),64)
            self.assertEqual(c[n].getfloat("rotation_distance"),4)
            self.assertEqual(c["tmc2209 "+n].getfloat("run_current"),1.1)
        self.assertEqual(set(c.sections()),allowed)
        self.assertEqual(c["printer"]["kinematics"],"none")
        self.assertFalse(c["force_move"].getboolean("enable_force_move"))
        self.assertNotIn("PD14",(FILES/"z-commissioning.cfg").read_text())

    def test_shared_queue_and_motion_guard(self):
        events=[]
        class Motor:
            def __init__(self): self.trapq=None
            def setup_itersolve(self,*a): pass
            def set_trapq(self,t): self.trapq=t
            def set_position(self,p): events.append(("position",p))
        class EnableLine:
            enabled=False
            def register_state_callback(self,fn): self.cb=fn
            def is_motor_enabled(self): return self.enabled
        class Enable:
            def __init__(self): self.lines={n:EnableLine() for n in m.NAMES}
            def lookup_enable(self,n): return self.lines[n]
            def set_motors_enable(self,names,state):
                self.assert_names=tuple(names)
                for n in names: self.lines[n].enabled=state
        class Gcode:
            def register_command(self,*args): pass
        class Cmd:
            def __init__(self,dist=.1,confirm=1): self.dist=dist;self.confirm=confirm
            def get_int(self,*a): return self.confirm
            def get_float(self,*a): return self.dist
            def error(self,s): return ValueError(s)
            def respond_info(self,s): events.append(("info",s))
        motors={n:Motor() for n in m.NAMES}
        enable=Enable()
        trapq=object()
        q=types.SimpleNamespace(allocate_trapq=lambda:trapq,lookup_trapq_append=lambda:lambda *a:events.append(("append",a)),
                                 note_mcu_movequeue_activity=lambda t:events.append(("activity",t)))
        th=types.SimpleNamespace(flush_step_generation=lambda:None,dwell=lambda t:events.append(("dwell",t)),wait_moves=lambda:None,get_last_move_time=lambda:10.)
        objects={**motors,"stepper_enable":enable,"gcode":Gcode(),"motion_queuing":q,"toolhead":th}
        printer=types.SimpleNamespace(load_object=lambda c,n:objects[n],lookup_object=objects.__getitem__,register_event_handler=lambda *a:None)
        config=types.SimpleNamespace(get_printer=lambda:printer,get_prefix_sections=lambda s:[types.SimpleNamespace(get_name=lambda n=n:n) for n in m.NAMES])
        group=m.ZGroup(config)
        self.assertTrue(all(x.trapq is trapq for x in motors.values()))
        with self.assertRaises(ValueError):group.jog(Cmd())
        # A fresh instance is required following a rejected unarmed jog.
        group=m.ZGroup(config)
        group.arm(Cmd())
        self.assertEqual(enable.assert_names,m.NAMES)
        group.jog(Cmd())
        appends=[e for e in events if e[0]=="append"]
        self.assertEqual(len(appends),1)
        self.assertIs(appends[0][1][0],trapq)
        self.assertAlmostEqual(group.limits.offset,.1)
        enable.lines[m.NAMES[1]].cb(11.,False)
        self.assertFalse(group.armed)
        with self.assertRaises(ValueError):group.jog(Cmd())
        with self.assertRaises(ValueError):group.arm(Cmd())

if __name__=="__main__":unittest.main()
