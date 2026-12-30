#!/usr/bin/env python3
"""Isolated manual endstop input test. No motion, heater, fan, relay or RatOS commands."""
import argparse
import configparser
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"phase8b"))
import read_cold_sensors as b
a=b.a
i=a.i
h=a.h
PINS={"x":"toolboard_t0:PA2","y":"PF3"}
BOARDS=b.BOARDS
VERSION=b.VERSION


def selected_pin(cfg,axis):
    raw=h.normalize_pin(h.get(cfg,"stepper_"+axis,"endstop_pin"),h.aliases(cfg))
    expected="mcu:PF3" if axis=="y" else PINS[axis]
    h.require(raw==expected,"Candidate pin or polarity changed: "+str(raw))
    return PINS[axis]


def verify_8b(report,phase8a_sha):
    h.require(report.get("stage")=="phase8b-cold-sensor-observation" and
              report.get("phase8a_sha256")==phase8a_sha and
              report.get("physical_sensor_observation_passed") is True,
              "Expected passed Phase 8B report")
    for flag in ("relay_or_ups_configured","heaters_or_motors_configured",
                 "printer_config_activated","operational","full_mcu_protocol_tested"):
        h.require(report.get(flag) is False,"Unexpected Phase 8B state: "+flag)
    rows=report.get("status_polls",[])
    h.require(len(rows)==10,"Incomplete Phase 8B observations")
    for name in b.SENSOR_NAMES:
        readings=[row[name] for row in rows]
        h.require(all(type(v) in (float,int) and 0<v<60 for v in readings) and
                  max(readings)-min(readings)<=3,"Phase 8B sensor range invalid")


def render(axis,pin,serials):
    h.require(axis in PINS and pin==PINS[axis],"Unreviewed endstop pin")
    h.require(serials=={s:h.BY_ID[s] for s in BOARDS},"Unexpected MCU identities")
    lines=["# Temporary isolated input test","[mcu]","serial: "+serials["mcu"],"",
           "[mcu toolboard_t0]","serial: "+serials["mcu toolboard_t0"],"",
           "[printer]","kinematics: none","max_velocity: 1","max_accel: 1","",
           "[gcode_button bench_"+axis+"]","pin: "+pin,"press_gcode:","release_gcode:",
           "debounce_delay: 0.02",""]
    text="\n".join(lines)+"\n"
    check_config(text,axis)
    return text


def check_config(text,axis):
    cfg=configparser.RawConfigParser(strict=True)
    cfg.read_string(text)
    allowed={"mcu":{"serial":h.BY_ID["mcu"]},
             "mcu toolboard_t0":{"serial":h.BY_ID["mcu toolboard_t0"]},
             "printer":{"kinematics":"none","max_velocity":"1","max_accel":"1"},
             "gcode_button bench_"+axis:{"pin":PINS[axis],"press_gcode":"","release_gcode":"",
                                        "debounce_delay":"0.02"}}
    h.require({s:dict(cfg.items(s)) for s in cfg.sections()}==allowed,
              "Configuration is outside the input-only allowlist")


def endpoints():
    # Only use the two exact verified USB identities; no other output pins.
    paths={}
    targets=[]
    for board in BOARDS:
        p=Path(h.BY_ID[board]);target=p.resolve(strict=True)
        h.require(p.is_symlink() and Path(h.ALIASES[board]).resolve(strict=True)==target
                  and stat.S_ISCHR(target.stat().st_mode),"Wrong or missing USB identity: "+board)
        targets.append(target)
        paths[board]=str(p)
    h.require(len(set(targets))==2,"MCU serial identities collide")
    return paths


def validate_switch(status,axis):
    for board,chip in zip(BOARDS,("stm32h723xx","stm32f072xb")):
        mcu=status[board]
        h.require(mcu["app"]=="Kalico" and mcu["mcu_version"]==VERSION and
                  mcu["mcu_constants"]["MCU"]==chip,"Unexpected firmware: "+board)
    state=status["gcode_button bench_"+axis]["state"]
    h.require(state in ("PRESSED","RELEASED"),"Unexpected button state")
    return state


def evaluate(phases):
    h.require(len(phases)==5,"Expected release, press, release, press, release")
    states=[]
    for group in phases:
        h.require(len(group)==5 and len(set(group))==1 and group[0] in ("PRESSED","RELEASED"),
                  "Input not stable during hold window")
        states.append(group[0])
    h.require(states[0]==states[2]==states[4] and states[1]==states[3] and states[0]!=states[1],
              "Two repeated press/release transitions not observed")
    return {"physical_released_native_state":states[0],"physical_pressed_native_state":states[1],
            "two_press_release_cycles":True,"generated_polarity_matches_pressed":states[1]=="PRESSED"}


def observe(text,root,axis,phases):
    cfg=root/"switch.cfg";sock=root/"api.sock";log=root/"klippy.log";tty=root/"tty"
    cfg.write_text(text);cfg.chmod(0o600)
    command=[sys.executable,str(i.KALICO/"klippy/klippy.py"),str(cfg),
             "-a",str(sock),"--api-server-file-mode","0600","-I",str(tty),"-l",str(log)]
    client=None
    proc=None
    try:
        with (root/"console.log").open("w") as console:
            proc=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=console,
                                  stderr=subprocess.STDOUT,start_new_session=True)
            deadline=time.monotonic()+35
            while time.monotonic()<deadline and proc.poll() is None:
                if sock.exists():
                    try:
                        client=b.Client(sock);break
                    except OSError:pass
                time.sleep(.25)
            h.require(client is not None,"Private socket not created; see log")
            while time.monotonic()<deadline:
                info=client.request("info")
                h.require(info.get("process_id")==proc.pid and info.get("config_file")==str(cfg),
                          "Wrong private instance")
                if info.get("state")=="ready":break
                h.require(info.get("state")=="startup","Klippy not ready: "+str(info.get("state_message"))[:300])
                time.sleep(.5)
            else:raise ValueError("Timed out waiting for sensor-only Klippy")
            fields={board:["app","mcu_version","mcu_constants"] for board in BOARDS}
            fields["gcode_button bench_"+axis]=["state"]
            print("Manual switch test: operate only the switch, not wiring or motors.",flush=True)
            for label in ("RELEASE","PRESS","RELEASE","PRESS","RELEASE"):
                print(f"{axis.upper()}: {label} the physical switch NOW; hold until the next instruction.",flush=True)
                time.sleep(4)
                row=[]
                for _ in range(5):
                    h.require(proc.poll() is None and client.request("info").get("state")=="ready",
                              "Klippy left ready state")
                    status=client.request("objects/query",{"objects":fields})["status"]
                    row.append(validate_switch(status,axis))
                    time.sleep(.25)
                print(label+": "+", ".join(row),flush=True)
                phases.append(row)
            result=evaluate(phases)
            return result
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("axis",choices=("x","y"))
    parser.add_argument("review_directory",type=Path)
    parser.add_argument("preflight_report",type=Path)
    parser.add_argument("phase8a_report",type=Path)
    parser.add_argument("phase8b_report",type=Path)
    parser.add_argument("--bench-isolated",action="store_true")
    parser.add_argument("--independently-protected-supply",action="store_true")
    args=parser.parse_args()
    h.require(args.bench_isolated and args.independently_protected_supply,
              "Confirm isolated heater/motor outputs and independently protected supply")
    def interrupted(signum,frame):raise RuntimeError("Interrupted")
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,interrupted)
    b.source_guard()
    # Obtain the actual artifacts already reviewed in earlier phases; these
    # paths are operator-specific run inputs, not committed personal data.
    base=args.review_directory
    prior=args.preflight_report
    cold=args.phase8a_report
    physical=args.phase8b_report
    _,sha=b.load_review(cold,base,prior)
    directory=a.private_path(physical.parent,"ratos-8b-",True)
    h.require(physical.name=="phase8b-audit.json" and physical.stat().st_uid==os.getuid(),
              "Wrong Phase 8B artifact")
    raw=i.read_bounded(directory/physical.name)
    verify_8b(json.loads(raw),sha)
    bundle,audit,_,_=a.j.verify_review(base)
    cfg,seen=h.parse(i.REPO,i.KALICO,h.validate_bundle(bundle))
    h.require(seen==audit["include_sha256"],"Template tree changed")
    pin=selected_pin(cfg,args.axis)
    text=render(args.axis,pin,endpoints())
    b.source_guard()
    root=Path(tempfile.mkdtemp(prefix="ratos-8c-"+args.axis+"-",dir=i.HOME))
    out=root/"phase8c-audit.json"
    print("Private switch session:",root,flush=True)
    report={"stage":"phase8c-physical-switch-review","axis":args.axis,"pin":pin,
            "phase8b_sha256":i.sha(raw),"switch_transitions_passed":False,
            "homing_tested":False,"fan_control_enabled":False,"operational":False,
            "printer_config_activated":False}
    failed=None
    report["status_polls"]=[]
    try:
        result=observe(text,root,args.axis,report["status_polls"])
        report.update(result,switch_transitions_passed=True)
    except Exception as exc:
        failed=exc
        report["error"]=str(exc)[:500]
    finally:
        with out.open("x") as f:json.dump(report,f,indent=2,allow_nan=False);f.write("\n")
        out.chmod(0o600)
        print("Phase 8C report:",out,flush=True)
        print("Temporary instance stopped; no fan, heater, motor or relay commands.",flush=True)
    if failed:raise failed

if __name__=="__main__":
    try:main()
    except Exception as exc:raise SystemExit("Phase 8C stopped: "+str(exc)) from exc
