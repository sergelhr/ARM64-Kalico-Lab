#!/usr/bin/env python3
"""Phase 8A: build an inert cold-sensor bench specification and exercise native ADC code on fake pins."""
import argparse
import configparser
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"phase7j"))
import preflight as j
i=j.i
h=j.h

STAGE="phase8a-cold-sensor-bench-review"
SOURCE_HASHES={
    "thermistor.py":"753050007f3907d92af74f1e0edbe9d132af4557332a7acb110bb0851ac02d09",
    "adc_temperature.py":"6f1b7e53782104727beaa9f4daeeb0b238ba0adc3351d24672692684c5276ddb",
    "temperature_sensor.py":"79c60ee67ee3df0cf4962350694a1f3d9cb73c75595e3a905861ea147d25f424",
    "temperature_sensors.cfg":"a1cabe89dd3ebe7498f4bc17b848c65117122bdcd809c8c570deeb4a30155810",
}
SENSORS={
    "bed":("heater_bed","mcu:PB1","Generic 3950",4700.),
    "hotend":("extruder","toolboard_t0:PA1","PT1000",2200.),
}
POWER={
    "relay":"BIGTREETECH Relay V1.2",
    "relay_firmware_repository_owner_confirmed":"https://github.com/galagithub/btt_relay_os",
    "reviewed_upstream_commit":"1b54e6beaf3ffcac24546ed0409559405663addd",
    "installed_binary_and_timers_verified":False,
    "relay_wiring_owner_reported":"bypassed",
    "ups":"BIGTREETECH UPS 24V V1.0",
    "ups_owner_reported":"previously_wired_now_disconnected",
    "ups_hold_up_time_verified":False,
    "automatic_cutoff_enabled":False,
    "automatic_restart_enabled":False,
    "power_loss_resume_enabled":False,
}

def verify_prior(report, candidate_raw, audit_raw, includes):
    h.require(report.get("stage")=="phase7j-power-and-runtime-preflight","Wrong Phase 7J report")
    for flag in ("hardware_tested","full_runtime_tested","operational",
                 "printer_config_activated","activation_authorized"):
        h.require(report.get(flag) is False,"Unexpected prior state: "+flag)
    h.require(report.get("candidate_sha256")==i.sha(candidate_raw) and
              report.get("phase7i_audit_sha256")==i.sha(audit_raw) and
              report.get("include_sha256")==includes,"Phase 7J artifact mismatch")
    h.require(report.get("native_parser") is True and
              report.get("all_reference_checks_match") is True and
              report.get("reference_checks")==66 and
              report.get("ps_on_review",{}).get("unassigned_in_review") is True and
              report.get("power_review",{}).get("automatic_power_cut_authorized") is False,
              "Incomplete Phase 7J review")

def derive(cfg):
    """No original includes, macros, output pins or real serial paths in the bench text."""
    groups=h.aliases(cfg)
    sensors={}
    for name,(section,pin,kind,pullup) in SENSORS.items():
        actual=h.normalize_pin(h.get(cfg,section,"sensor_pin"),groups)
        h.require(actual==pin and h.get(cfg,section,"sensor_type")==kind,
                  "Unexpected sensor pin/type: "+name)
        actual_pullup=float(cfg.get(section,"pullup_resistor",fallback="4700"))
        inline=float(cfg.get(section,"inline_resistor",fallback="0"))
        h.require(actual_pullup==pullup and inline==0,"Unexpected sensor calibration: "+name)
        sensors[name]={"source_section":section,"sensor_pin":pin.removeprefix("mcu:"),
                       "sensor_type":kind,"pullup_resistor":pullup,"inline_resistor":inline,
                       "min_temp":0,"max_temp":60}
    text=render(sensors)
    verify_inert(text,sensors)
    return sensors,text

def render(sensors):
    lines=["# PHASE 8A INERT REVIEW ONLY - serial endpoints intentionally invalid",
           "[mcu]","serial: /dev/ratos-phase8-inactive-manta","",
           "[mcu toolboard_t0]","serial: /dev/ratos-phase8-inactive-orbitool","",
           "[printer]","kinematics: none","max_velocity: 1","max_accel: 1",""]
    for name,sensor in sensors.items():
        lines.append("[temperature_sensor bench_"+name+"]")
        lines.extend(f"{k}: {v}" for k,v in sensor.items() if k!="source_section")
        lines.append("")
    return "\n".join(lines)+"\n"

def verify_inert(text,sensors):
    cfg=configparser.RawConfigParser(strict=True)
    cfg.read_string(text)
    allowed={"mcu":{"serial":"/dev/ratos-phase8-inactive-manta"},
             "mcu toolboard_t0":{"serial":"/dev/ratos-phase8-inactive-orbitool"},
             "printer":{"kinematics":"none","max_velocity":"1","max_accel":"1"}}
    for name,(section,pin,kind,pullup) in SENSORS.items():
        allowed["temperature_sensor bench_"+name]={"sensor_type":kind,
            "sensor_pin":pin.removeprefix("mcu:"),"pullup_resistor":str(pullup),
            "inline_resistor":"0.0","min_temp":"0","max_temp":"60"}
    h.require({s:dict(cfg.items(s)) for s in cfg.sections()}==allowed,
              "Bench config has an unexpected section, pin or option")
    return cfg

class FakeADC:
    def setup_adc_callback(self,period,callback):
        self.period,self.callback=period,callback
    def setup_adc_sample(self,period,count,**kwargs):
        self.sample=(period,count,kwargs)
    def get_last_value(self):
        return self.last
    def emit(self,value):
        self.last=(value,1.)
        self.callback(1.,value)

class FakePrinter:
    def __init__(self):
        self.adcs={}
        self.factories={}
        self.registered={}
        self.diagnostic=[]
        self.pins=SimpleNamespace(setup_pin=self.setup_pin)
        self.heaters=SimpleNamespace(add_sensor_factory=self.factories.__setitem__,
            setup_sensor=lambda c:self.factories[c.get("sensor_type")](c),
            register_sensor=lambda c,s:self.registered.__setitem__(c.get_name(),s))
        self.objects={"pins":self.pins,"heaters":self.heaters,
            "query_adc":SimpleNamespace(register_adc=lambda n,a:None),
            "error_mcu":SimpleNamespace(add_clarify=lambda name,cb:self.diagnostic.append(cb))}
    def setup_pin(self,kind,pin):
        h.require(kind=="adc" and pin in ("PB1","toolboard_t0:PA1") and
                  pin not in self.adcs,"Fake ADC allowlist violation")
        adc=self.adcs[pin]=FakeADC()
        return adc
    def lookup_object(self,name):
        return self.objects[name]
    def load_object(self,config,name):
        return self.objects[name]

def native_simulation(kalico,text,sensors):
    extras=Path(kalico)/"klippy/extras"
    for f,digest in SOURCE_HASHES.items():
        h.require(i.sha((extras/f).read_bytes())==digest,"Native sensor source mismatch: "+f)
    from klippy.configfile import ConfigWrapper
    from klippy.extras import adc_temperature,thermistor,temperature_sensor,danger_options
    for module in (adc_temperature,thermistor,temperature_sensor,danger_options):
        h.require(Path(module.__file__).resolve().parent==extras.resolve(),"Unexpected native module")
    p=FakePrinter()
    cfg=verify_inert(text,sensors)
    cfg.add_section("danger_options")
    wrapper=lambda s:ConfigWrapper(p,cfg,{},s)
    # Set native safety defaults in this process only.
    danger_options.load_config(wrapper("danger_options"))
    h.require(not danger_options.get_danger_options().temp_ignore_limits,"ADC range checking disabled")
    adc_temperature.load_config(wrapper("printer"))
    definitions=configparser.RawConfigParser()
    definitions.read(extras/"temperature_sensors.cfg")
    section="thermistor Generic 3950"
    thermistor.load_config_prefix(ConfigWrapper(p,definitions,{},section))
    result={}
    for name,opts in sensors.items():
        obj=temperature_sensor.load_config_prefix(wrapper("temperature_sensor bench_"+name))
        adc=p.adcs[opts["sensor_pin"]]
        period,count,limits=adc.sample
        h.require(count==8 and limits["range_check_count"]==4 and
                  0<limits["minval"]<limits["maxval"]<1,"Native ADC checks not installed")
        # Independent nominal resistance at room temperature (not a measured sample).
        resistance=100000. if name=="bed" else 1000.*(1+3.9083e-3*25-5.775e-7*25**2)
        value=resistance/(resistance+opts["pullup_resistor"])
        adc.emit(value)
        room=obj.get_status(2.)["temperature"]
        h.require(abs(room-25)<0.1 and obj.get_temp(2.)[1]==0. and not obj.is_adc_faulty(),
                  "Nominal simulated temperature failed")
        # Native callback and ADC range both see synthetic temperatures outside the cold test window.
        converter=obj.sensor.adc_convert
        faults=[]
        for temp in (-5.,70.):
            synthetic=converter.calc_adc(temp)
            adc.emit(synthetic)
            outside=not limits["minval"]<=synthetic<=limits["maxval"]
            h.require(outside and obj.is_adc_faulty(),"Native range detection failed")
            faults.append({"synthetic_temperature_c":temp,"outside_adc_window":outside,
                           "status_fault":True})
        result[name]={"simulated_room_temperature_c":room,"adc_pin":opts["sensor_pin"],
            "adc_range_check_count":limits["range_check_count"],"fault_cases":faults,
            "heater_target":0.0}
    h.require(len(p.adcs)==2 and len(p.registered)==2,"Unexpected fake objects")
    return {"scope":"native sensor/ADC conversion with fake pins; no physical samples",
            "source_sha256":SOURCE_HASHES,"sensors":result,"physical_io":False}

def private_path(p,prefix,is_dir=False):
    p=Path(p)
    h.require(not p.is_symlink() and (p.is_dir() if is_dir else p.is_file()) and
              p.stat().st_uid==os.getuid() and p.resolve().parent==i.HOME and
              p.name.startswith(prefix),"Unexpected private artifact: "+str(p))
    return p

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review_directory",type=Path)
    parser.add_argument("preflight_report",type=Path)
    args=parser.parse_args()
    i.guard()
    directory=private_path(args.review_directory,"ratos-phase7i-review-",True)
    prior_dir=private_path(args.preflight_report.parent,"ratos-phase7j-preflight-",True)
    h.require(args.preflight_report.name=="phase7j-preflight.json" and
              args.preflight_report.stat().st_uid==os.getuid(),"Unexpected Phase 7J file")
    candidate,audit,raw,audit_raw=j.verify_review(directory)
    prior_raw=i.read_bounded(prior_dir/"phase7j-preflight.json")
    prior=json.loads(prior_raw)
    cfg,includes=h.parse(i.REPO,i.KALICO,h.validate_bundle(candidate))
    h.require(includes==audit["include_sha256"],"Template tree changed")
    verify_prior(prior,raw,audit_raw,includes)
    h.require(j.inspect_ps_on(cfg)["unassigned_in_review"],"Power output was added")
    sensors,text=derive(cfg)
    simulation=native_simulation(i.KALICO,text,sensors)
    i.guard()
    out=Path(tempfile.mkdtemp(prefix="ratos-phase8a-review-",dir=i.HOME))/"phase8a-audit.json"
    data={"stage":STAGE,"candidate_sha256":i.sha(raw),"phase7j_sha256":i.sha(prior_raw),
          "bench_sections":sensors,"inert_config_text":text,"simulation":simulation,
          "power_review":POWER,"hardware_tested":False,"physical_connection_authorized":False,
          "printer_config_activated":False,"activation_authorized":False,"operational":False}
    with out.open("x") as f:json.dump(data,f,indent=2,allow_nan=False);f.write("\n")
    out.chmod(0o600)
    print("Phase 8A cold-sensor bench review:",out)
    print("Native sensor/ADC simulation passed. No heating, motion, relay action or device I/O.")

if __name__=="__main__":
    try:main()
    except Exception as exc:raise SystemExit("Phase 8A blocked: "+str(exc)) from exc
