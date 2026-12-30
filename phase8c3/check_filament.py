#!/usr/bin/env python3
"""Read two Orbiter smart sensor inputs; no extrusion, heat, or macro actions."""
import argparse
import configparser
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"phase8c2"))
import check_fans as f
c=f.c
b=f.b
a=f.a
i=f.i
h=f.h
PINS={"filament":"^toolboard_t0:PA8","unload":"^toolboard_t0:PA9"}
SOURCES={"filament":("filament_switch_sensor toolhead_filament_sensor_t0","switch_pin"),
         "unload":("gcode_button filament_sensor_button","pin")}
# Smart Sensor multiplexes unload and tangle on PA9. No tangle force applied.
# Twice check presence and absence; twice check unload while filament present.
STEPS=[
    ("REMOVE filament; release unload button",False,False),
    ("INSERT filament into the sensor only; release button",True,False),
    ("PRESS and HOLD unload button; leave filament inserted",True,True),
    ("RELEASE unload button; leave filament inserted",True,False),
    ("PRESS and HOLD unload button again",True,True),
    ("RELEASE unload button",True,False),
    ("REMOVE filament",False,False),
    ("INSERT filament again into the sensor only",True,False),
    ("REMOVE filament again; release button",False,False),
]


def verify_fan(raw,prior_sha):
    report=json.loads(raw)
    h.require(report.get("stage")=="phase8c2-fan-observation" and
              report.get("phase8b_sha256")==prior_sha and report.get("fan_sweep_completed") is True
              and report.get("hotend_max_power")==.5 and report.get("hotend_cycle_time")==.0001
              and report.get("hotend_fault_duty")==0 and not report.get("cleanup_fan_commands_failed"),
              "Expected passed cold fan sweep")
    for flag in ("heaters_or_motors_configured","relay_or_ups_configured","printer_config_activated","operational"):
        h.require(report.get(flag) is False,"Unexpected prior fan state: "+flag)
    for name in ("part","hotend"):
        for row in report["steps"][name]:
            h.require(row["expected_duty"]==row["requested"]*float(f.FANS[name]["max_power"]),
                      "Prior fan duty mismatch")
            for rpm in row["rpm_polls"]:
                f.sample(name,row["requested"],{"value":row["requested"],"power":row["expected_duty"],"rpm":rpm})
    summary=f.summarize(report["steps"])
    h.require(summary==report["fan_observations"],"Prior fan report inconsistent")
    for name,row in summary.items():
        h.require(row["tachometer_rotation_seen"] and row["lower_speed_response_seen"] and row["zero_command_rpm"]==0,
                  "Prior fan observation incomplete: "+name)
    return summary


def allowed():
    result={"mcu":{"serial":h.BY_ID["mcu"]},
            "mcu toolboard_t0":{"serial":h.BY_ID["mcu toolboard_t0"]},
            "printer":{"kinematics":"none","max_velocity":"1","max_accel":"1"}}
    result.update({"gcode_button bench_"+name:{"pin":pin,"press_gcode":"","release_gcode":"",
                                              "debounce_delay":"0.02"} for name,pin in PINS.items()})
    return result


def verify_config(text):
    cfg=configparser.RawConfigParser(strict=True);cfg.read_string(text)
    h.require({s:dict(cfg.items(s)) for s in cfg.sections()}==allowed() and not cfg.defaults(),
              "Temporary configuration outside two-input allowlist")


def derive(cfg,serials):
    for name,(section,option) in SOURCES.items():
        actual=h.normalize_pin(h.get(cfg,section,option),h.aliases(cfg))
        h.require(actual==PINS[name],"Candidate pin/polarity mismatch: "+name+" "+str(actual))
    h.require(serials=={s:h.BY_ID[s] for s in b.BOARDS},"Unexpected MCU identities")
    lines=[]
    for section,opts in allowed().items():
        lines.append("["+section+"]")
        lines.extend(f"{k}: {v}" for k,v in opts.items());lines.append("")
    text="\n".join(lines)+"\n"
    verify_config(text)
    return text


class InputClient(f.FanClient):
    # Reuse EOF-aware framing and bounded startup retry; disable both mutation routes.
    def _rpc(self,method,params):
        h.require(method in ("info","objects/query"),"Only input observation allowed")
        return super()._rpc(method,params)
    def set_fan(self,*args):
        raise ValueError("Fan commands not allowed in input test")


def status(client,proc):
    h.require(proc.poll() is None and client.request("info").get("state")=="ready",
              "Private input instance not ready")
    fields={s:["app","mcu_version","mcu_constants"] for s in b.BOARDS}
    fields.update({"gcode_button bench_"+name:["state"] for name in PINS})
    data=client.request("objects/query",{"objects":fields})["status"]
    for board,chip in zip(b.BOARDS,("stm32h723xx","stm32f072xb")):
        mcu=data[board]
        h.require(mcu["app"]=="Kalico" and mcu["mcu_version"]==b.VERSION and
                  mcu["mcu_constants"]["MCU"]==chip,"Unexpected firmware: "+board)
    result={name:data["gcode_button bench_"+name]["state"] for name in PINS}
    h.require(all(s in ("PRESSED","RELEASED") for s in result.values()),"Unexpected input state")
    return result


def expected(present,unload):
    return {"filament":"PRESSED" if present else "RELEASED","unload":"PRESSED" if unload else "RELEASED"}


def evaluate(rows):
    h.require(len(rows)==len(STEPS),"Incomplete input sequence")
    for row,(label,present,unload) in zip(rows,STEPS):
        samples=row["samples"]
        h.require(row["instruction"]==label and len(samples)>=10,
                  "Incomplete observation: "+label)
        # Allow either a held signal or a conditioned unload pulse. On a
        # press window, presence must stay asserted and PA9 must assert
        # at least once. On other windows both final states must settle.
        if unload:
            h.require(all(sample["filament"]=="PRESSED" for sample in samples) and
                      any(sample["unload"]=="PRESSED" for sample in samples),
                      "Unload assertion absent or filament state changed: "+label)
        else:
            h.require(all(sample==expected(present,False) for sample in samples[-5:]),
                      "Unexpected transition or polarity: "+label)
            if label.startswith(("INSERT","REMOVE")) and label!=STEPS[0][0]:
                h.require(all(sample["unload"]=="RELEASED" for sample in samples),
                          "Unexpected unload signal during filament action: "+label)
    return {"filament_presence_transitions_passed":True,"unload_button_transitions_passed":True,
            "both_inputs_independent_in_test":True,"generated_polarity_matches":True}


def action_window(value):
    seconds=int(value)
    if not 7<=seconds<=30:
        raise argparse.ArgumentTypeError("Action window must be 7–30 seconds")
    return seconds


def observe(text,root,record,action_seconds=7):
    verify_config(text)
    cfg=root/"filament.cfg";sock=root/"api.sock";log=root/"klippy.log";tty=root/"tty"
    cfg.write_text(text);cfg.chmod(0o600)
    command=[sys.executable,str(i.KALICO/"klippy/klippy.py"),str(cfg),
             "-a",str(sock),"--api-server-file-mode","0600","-I",str(tty),"-l",str(log)]
    client=None;proc=None
    try:
        with (root/"console.log").open("w") as console:
            proc=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=console,stderr=subprocess.STDOUT,
                                  start_new_session=True)
            client=f.wait_ready(proc,sock,cfg,log,record,client_factory=InputClient)
            print("Manual sensor test. Insert filament only far enough to trigger the sensor; do not force into the cold hotend.",flush=True)
            print("Hold each condition until the next instruction. Do not pull against the sensor to simulate a tangle.",flush=True)
            for label,present,unload in STEPS:
                print(f"{label} NOW — {action_seconds} seconds",flush=True)
                row={"instruction":label,"samples":[]}
                record["status_polls"].append(row)
                deadline=time.monotonic()+action_seconds
                while time.monotonic()<deadline:
                    row["samples"].append(status(client,proc));time.sleep(.10)
                states=list(dict.fromkeys((r["filament"],r["unload"]) for r in row["samples"]))
                print("Observed (filament, unload): "+str(states)+"; final: "+str(row["samples"][-1]),flush=True)
            record.update(evaluate(record["status_polls"]))
    finally:
        if client is not None:client.close()
        if proc is not None and proc.poll() is None:
            try:os.killpg(proc.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                proc.wait(timeout=5)
        cfg.unlink(missing_ok=True)


def report_bytes(path,prefix,name):
    directory=a.private_path(path.parent,prefix,True)
    h.require(path.name==name and path.stat().st_uid==os.getuid(),"Wrong evidence artifact")
    return i.read_bounded(directory/name)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("review_directory","preflight_report","phase8a_report","phase8b_report","x_report","y_report","fan_report"):
        parser.add_argument(name,type=Path)
    for flag in ("bench-isolated","independently-protected-supply","controller-fan-observed"):
        parser.add_argument("--"+flag,action="store_true")
    parser.add_argument("--action-seconds",type=action_window,default=7,
                        help="Seconds per manual action (7–30); use 20 for extra handling time")
    args=parser.parse_args()
    h.require(args.bench_isolated and args.independently_protected_supply and args.controller_fan_observed,
              "Confirm isolated heater/motor outputs, protected supply and observed controller fan")
    def interrupted(signum,frame):raise RuntimeError("Interrupted")
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,interrupted)
    b.source_guard()
    _,sha=b.load_review(args.phase8a_report,args.review_directory,args.preflight_report)
    raw=report_bytes(args.phase8b_report,"ratos-8b-","phase8b-audit.json")
    c.verify_8b(json.loads(raw),sha)
    for axis,path in (("x",args.x_report),("y",args.y_report)):
        f.verify_switch(report_bytes(path,"ratos-8c-"+axis+"-","phase8c-audit.json"),axis,i.sha(raw))
    fan_raw=report_bytes(args.fan_report,"ratos-8c2-fan-","phase8c2-audit.json")
    verify_fan(fan_raw,i.sha(raw))
    bundle,audit,_,_=a.j.verify_review(args.review_directory)
    cfg,seen=h.parse(i.REPO,i.KALICO,h.validate_bundle(bundle))
    h.require(seen==audit["include_sha256"],"Template tree changed")
    text=derive(cfg,c.endpoints())
    b.source_guard()
    root=Path(tempfile.mkdtemp(prefix="ratos-8c3-filament-",dir=i.HOME))
    out=root/"phase8c3-audit.json"
    print("Private filament session:",root,flush=True)
    data={"stage":"phase8c3-smart-sensor-input-review","phase8b_sha256":i.sha(raw),"phase8c2_sha256":i.sha(fan_raw),
          "owner_confirmed_controller_fan_rotation":True,
          "owner_reported_hotend_fan":{"model":"Sunon KDE1204PFV2","rated_voltage":12,
                                      "candidate_max_power":.5,"candidate_cycle_time":.0001,
                                      "production_shutdown_behavior_validated":False},
          "pins":PINS,"action_seconds":args.action_seconds,"native_crc_reconnects":0,"status_polls":[],"input_test_passed":False,
          "runout_macros_tested":False,"tangle_detection_tested":False,
          "heaters_or_motors_configured":False,"fan_control_enabled":False,"relay_or_ups_configured":False,
          "printer_config_activated":False,"operational":False}
    failed=None
    try:
        observe(text,root,data,args.action_seconds);data["input_test_passed"]=True
    except Exception as exc:
        failed=exc;data["error"]=str(exc)[:500]
    finally:
        with out.open("x") as file:json.dump(data,file,indent=2,allow_nan=False);file.write("\n")
        out.chmod(0o600)
        print("Phase 8C3 report:",out,flush=True)
        print("Temporary instance stopped; no runout, unloading, heating or movement macros executed.",flush=True)
    if failed:raise failed

if __name__=="__main__":
    try:main()
    except Exception as exc:raise SystemExit("Phase 8C3 stopped: "+str(exc)) from exc
