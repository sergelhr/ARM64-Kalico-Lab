#!/usr/bin/env python3
"""Real pinned imports, model, parser and resonance executor with fake hardware."""
import contextlib
import hashlib
import importlib
import importlib.metadata
import json
import math
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from check_phase7b import FakePrinter, FakeConfig, require, expect_error

class Config(FakeConfig):
    def getfloat(self, name, default=None, **kw):
        return default

class FakeClock:
    def __init__(self): self.t=0.
    def monotonic(self): return self.t
    def pause(self,t): self.t=t; return t

def heat_review(heat, p):
    p.reactor=SimpleNamespace(monotonic=time.monotonic,pause=lambda t:time.sleep(max(0,t-time.monotonic())))
    pred=heat.ThresholdPredictor(p)
    expect_error(ValueError, lambda:pred._do_predict_threshold(float("nan"),30), "invalid prediction input")
    # Actual pyGAM fit in the child, using the original pinned V-Core 4 data.
    value=pred.predict_threshold(50.,1920.)
    require(math.isfinite(value) and value>=12.5,"Model prediction failed")
    pred._do_predict_threshold=lambda *args:float("nan")
    expect_error(p.command_error,lambda:pred.predict_threshold(50.,1920.),"nonfinite worker output")
    avg=heat.RunningAverage(2)
    for n in (1.,2.,3.): avg.add(n)
    require(avg.get_average()==2.5,"moving average")
    expect_error(ValueError,lambda:avg.add(float("nan")),"nonfinite sample")
    require(avg.get_average()==2.5,"bad sample mutated moving average")
    p.reactor=FakeClock()
    p.objects["gcode"]=SimpleNamespace()
    clock=[0.]
    @contextlib.contextmanager
    def stream(cb):
        for i in range(4):
            clock[0]+=.01
            cb({"time":clock[0],"dist":.1+.00002*clock[0]})
        yield
    c=Config(p,"heat-review")
    s=heat.BeaconZRateSession(c,SimpleNamespace(streaming_session=stream),4,3,1)
    _,rate,_=s.get_next_z_rate()
    require(math.isclose(rate,20.,abs_tol=1e-6),"synthetic sample rate")
    @contextlib.contextmanager
    def empty(cb): yield
    s=heat.BeaconZRateSession(c,SimpleNamespace(streaming_session=empty),4,3,1)
    expect_error(p.command_error,s.get_next_z_rate,"sample stream timeout")
    return {"pygam_model_fit":"passed","prediction_worker":"passed","prediction_nm_per_s":float(value),
            "synthetic_z_rate":"passed","nonfinite_sample_rejected":True,"sample_timeout_rejected":True,
            "model_validated_for_vcore32h":False}

class FakeHead:
    def __init__(self):
        self.pos=[10.,20.,30.,0.]
        self.moves=[]
        self.homed="xyz"
        self.fail=False
        self.limits={"max_accel":1000.,"max_velocity":100.,"minimum_cruise_ratio":.5}
        self.kin=SimpleNamespace(get_status=lambda t:{"homed_axes":self.homed},
            max_velocities=[100.,100.,5.],max_accels=[1000.,1000.,50.])
    def get_position(self): return self.pos[:]
    def get_status(self,t): return self.limits.copy()
    def get_kinematics(self): return self.kin
    def set_max_velocities(self,v,a,*args): self.limits["max_accel"]=a
    def limit_next_junction_speed(self,v): pass
    def move(self,pos,speed):
        if self.fail: raise RuntimeError("injected fake move failure")
        require(all(math.isfinite(x) for x in pos+[speed]) and pos[2:]==[30.,0.],"unexpected fake move")
        self.moves.append(pos[:]); self.pos=pos[:]

def resonance_review(rg, native, p):
    p.reactor=FakeClock()
    head=FakeHead()
    p.objects["toolhead"]=head
    shaping=[]
    p.objects["input_shaper"]=SimpleNamespace(disable_shaping=lambda:shaping.append("off"),
                                            enable_shaping=lambda:shaping.append("on"))
    def script(cmd):
        fields=dict(item.split("=") for item in cmd.split()[1:])
        head.limits.update(max_accel=float(fields["ACCEL"]),max_velocity=float(fields["VELOCITY"]),
                           minimum_cruise_ratio=float(fields["MINIMUM_CRUISE_RATIO"]))
    g=SimpleNamespace(error=p.command_error,get_int=lambda *args:0,run_script=script,
                      respond_info=lambda *args:None,get=lambda *args:"x")
    p.objects["gcode"]=g
    c=Config(p,"resonance-review")
    vg=rg.VibrationGenerator.__new__(rg.VibrationGenerator)
    vg.freq=20.; vg.time=.2; vg.accel_per_hz=25.
    seq=vg.fixed_sequence()
    require(len(seq)==16 and math.isclose(seq[-1][0],.2),"fixed sequence duration")
    rg._validate_sequence(seq,g)
    vg.freq=float("nan")
    expect_error(ValueError,vg.fixed_sequence,"invalid frequency")
    for value in ("0,0","nan,1","1e308,1e308,1"):
        g.get=lambda *args,value=value:value
        expect_error(p.command_error,lambda:rg._parse_axis(g),"invalid axis")
    g.get=lambda *args:"1e308,1e308"
    axis=rg._parse_axis(g)
    require(math.isclose(math.hypot(*axis.get_point(1.)),1.),"normalization")
    initial=head.limits.copy()
    kv=head.kin.max_velocities[:]; ka=head.kin.max_accels[:]
    executor=native.ResonanceTestExecutor(c)
    executor.run_test(seq,axis,g)
    require(all(math.isclose(x,y,abs_tol=1e-8) for x,y in zip(head.pos,[10.,20.,30.,0.])),"fixed sequence drift")
    require(head.limits==initial and shaping==["off","on"],"limits not restored")
    head.fail=True
    expect_error(RuntimeError,lambda:executor.run_test(seq,axis,g),"injected move failure")
    require(head.limits==initial and shaping==["off","on"]*2
            and head.kin.max_velocities==kv and head.kin.max_accels==ka,"failed move did not restore native limits")
    head.homed="xy"
    expect_error(p.command_error,lambda:rg._require_homed(p,head,g),"unhomed Z")
    gen=native.SweepingVibrationsTestGenerator(c)
    gen.vibration_generator.freq_start=5.
    gen.vibration_generator.freq_end=6.
    rg._validate_sequence(gen.gen_test(),g)
    return {"native_resonance_executor":"passed","fixed_sequence":"passed",
            "native_sweep_sequence":"passed","native_limit_restoration_on_failure":"passed",
            "invalid_axis_and_unhomed_rejected":True,"fake_moves":len(head.moves),"physical_moves":0}

def main():
    repo,kalico,output,candidate=map(Path,sys.argv[1:])
    from klippy import compat
    compat.install()
    from klippy.gcode import GCodeDispatch
    from klippy.extras import beacon_adaptive_heat_soak as heat, resonance_generator as rg, resonance_tester as native
    p=FakePrinter(GCodeDispatch.error)
    names=["ratos","named_offsets","ratos_homing","beacon_mesh","beacon_true_zero_correction",
           "beacon_user_z_offset","ratos_beacon_compat","beacon_adaptive_heat_soak","resonance_generator"]
    hashes={}
    for name in names:
        mod=importlib.import_module("klippy.extras."+name)
        source=repo/"configuration/klippy"/(name+".py")
        require(Path(mod.__file__).resolve()==source.resolve(),"unexpected source "+name)
        expect_error(ValueError,lambda:mod.load_config(Config(p,name)),"live load "+name)
        hashes[name]=hashlib.sha256(source.read_bytes()).hexdigest()
    model=heat_review(heat,p)
    resonance=resonance_review(rg,native,p)
    import check_phase5
    payload=json.loads(candidate.read_text())
    require(not payload["operational"] and not payload["hardwareTested"],"not synthetic")
    require(len(payload["results"])==1 and payload["results"][0]["label"]=="ratrig-vcore32h-400-review","candidate mismatch")
    result=check_phase5.parse(repo,kalico,payload["results"][0])
    require(result["non_native_section_prefixes"]==[],"unresolved section prefixes")
    data={"stage":"phase7d-remaining-runtime-review","hardware_tested":False,"operational":False,
          "printer_config_activated":False,"live_loaders_rejected":True,"linked_load_blocked":names,
          "heat_soak":model,"resonance":resonance,"source_sha256":hashes,
          "generated_configuration":{"native_parser":True,"unresolved":[],"operational":False},
          "dependencies":{k:importlib.metadata.version(k) for k in ("pygam","scipy","numpy","progressbar2","python-utils")},
          "board_aliases":"udev rule installed by overlay; physical boot verification required"}
    output.write_text(json.dumps(data,indent=2,sort_keys=True)+"\n")
    print(json.dumps(data,indent=2,sort_keys=True))

if __name__=="__main__": main()
