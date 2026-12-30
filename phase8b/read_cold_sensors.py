#!/usr/bin/env python3
"""Supervised, temporary Kalico sensor-only bench session; no installed configuration changes."""
import argparse
import configparser
import json
import math
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"phase8"))
import prepare_cold_bench as a
i=a.i
h=a.h
VERSION="v2026.12.00-1-gd13618c6"
SENSOR_NAMES=("temperature_sensor bench_bed","temperature_sensor bench_hotend")
BOARDS=("mcu","mcu toolboard_t0")
STUBS=("/dev/ratos-phase8-inactive-manta","/dev/ratos-phase8-inactive-orbitool")
FIELDS={s:["temperature","measured_min_temp","measured_max_temp"] for s in SENSOR_NAMES}
FIELDS.update({"heaters":["available_heaters","available_sensors"],
               "mcu":["app","mcu_version","mcu_constants"],"mcu toolboard_t0":["app","mcu_version","mcu_constants"]})


def require_stopped():
    state=subprocess.check_output(["systemctl","show","-p","ActiveState","--value","klipper.service"],text=True).strip()
    h.require(state=="inactive","Stop the preview klipper service manually first")


def source_guard():
    i.guard()
    require_stopped()
    subprocess.run(["git","-C",str(i.KALICO),"diff","--quiet","HEAD","--",
                    "klippy","scripts"],check=True)
    # No other local Klippy process should own either port.
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args=(proc/"cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        h.require(not any(x.endswith(b"/klippy/klippy.py") or x==b"klippy.py" for x in args),
                  "Another Klippy process is already running")


def load_review(path,review_dir,preflight):
    d=a.private_path(path.parent,"ratos-phase8a-review-",True)
    h.require(path.name=="phase8a-audit.json" and path.stat().st_uid==os.getuid(),
              "Wrong Phase 8A artifact")
    report_raw=i.read_bounded(d/path.name)
    report=json.loads(report_raw)
    for flag in ("hardware_tested","physical_connection_authorized","printer_config_activated",
                 "activation_authorized","operational"):
        h.require(report.get(flag) is False,"Unexpected Phase 8A state: "+flag)
    h.require(report.get("stage")==a.STAGE and report.get("simulation",{}).get("physical_io") is False,
              "Wrong Phase 8A scope")
    candidate,audit,raw,audit_raw=a.j.verify_review(a.private_path(review_dir,"ratos-phase7i-review-",True))
    prior_dir=a.private_path(preflight.parent,"ratos-phase7j-preflight-",True)
    h.require(preflight.name=="phase7j-preflight.json" and preflight.stat().st_uid==os.getuid(),
              "Wrong Phase 7J artifact")
    prior_raw=i.read_bounded(prior_dir/preflight.name)
    cfg,includes=h.parse(i.REPO,i.KALICO,h.validate_bundle(candidate))
    h.require(includes==audit["include_sha256"],"Template tree changed")
    a.verify_prior(json.loads(prior_raw),raw,audit_raw,includes)
    h.require(report["candidate_sha256"]==i.sha(raw) and report["phase7j_sha256"]==i.sha(prior_raw),
              "Phase 8A input mismatch")
    sensors,text=a.derive(cfg)
    h.require(report["bench_sections"]==sensors and report["inert_config_text"]==text,
              "Phase 8A specification changed")
    sim=a.native_simulation(i.KALICO,text,sensors)
    h.require(report["simulation"]==sim,"Phase 8A simulation mismatch")
    return text,i.sha(report_raw)


def materialize(text):
    # Independently revalidate allowlist before substituting the TWO known USB endpoints.
    a.verify_inert(text,{})
    result=text
    resolved=[]
    for section,stub in zip(BOARDS,STUBS):
        path=Path(h.BY_ID[section]); alias=Path(h.ALIASES[section])
        target=path.resolve(strict=True)
        h.require(path.is_symlink() and alias.resolve(strict=True)==target
                  and stat.S_ISCHR(target.stat().st_mode),"Wrong or missing USB identity: "+section)
        resolved.append(target)
        result=result.replace(stub,str(path))
    h.require(len(set(resolved))==2,"MCU serial identities collide")
    # Reverse exactly the known substitutions; no other configuration may differ.
    back=result
    for section,stub in zip(BOARDS,STUBS):
        back=back.replace(h.BY_ID[section],stub)
    h.require(back==text,"Unexpected config delta")
    return result


class Client:
    def __init__(self,path):
        self.socket=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.socket.settimeout(4)
        try:self.socket.connect(str(path))
        except OSError:
            self.socket.close()
            raise
        self.buffer=b""
        self.id=0
    def close(self):
        self.socket.close()
    def request(self,method,params=None):
        h.require(method in ("info","objects/query"),"Only observation endpoints allowed")
        self.id+=1
        self.socket.sendall(json.dumps({"id":self.id,"method":method,"params":params or {}}).encode()+b"\x03")
        while b"\x03" not in self.buffer:
            chunk=self.socket.recv(65536)
            h.require(chunk,"Klippy socket closed")
            self.buffer+=chunk
            h.require(len(self.buffer)<1048576,"Oversized Klippy response")
        raw,self.buffer=self.buffer.split(b"\x03",1)
        message=json.loads(raw)
        h.require(message.get("id")==self.id and "error" not in message and
                  isinstance(message.get("result"),dict),"Klippy API error: "+str(message)[:300])
        return message["result"]


def validate_status(status):
    heat=status["heaters"]
    h.require(heat["available_heaters"]==[] and set(SENSOR_NAMES)<=set(heat["available_sensors"]),
              "Unexpected heaters or sensors")
    for board,chip in zip(BOARDS,("stm32h723xx","stm32f072xb")):
        mcu=status[board]
        h.require(mcu["app"]=="Kalico" and mcu["mcu_version"]==VERSION and mcu["mcu_constants"]["MCU"]==chip,
                  "Unexpected MCU firmware identity: "+board)
    readings={}
    for name in SENSOR_NAMES:
        sample=status[name]
        t=sample["temperature"]
        h.require(type(t) in (float,int) and math.isfinite(t) and 0<t<60,
                  "Missing or out-of-range cold sensor: "+name)
        h.require(type(sample["measured_min_temp"]) in (int,float) and
                  0<sample["measured_min_temp"]<=t<=sample["measured_max_temp"]<60,
                  "Invalid sensor history: "+name)
        readings[name]=t
    return readings


def observe(text,root,ambient):
    cfg=root/"cold.cfg";sock=root/"api.sock";log=root/"klippy.log";tty=root/"tty"
    cfg.write_text(text);cfg.chmod(0o600)
    command=[sys.executable,str(i.KALICO/"klippy/klippy.py"),str(cfg),
             "-a",str(sock),"--api-server-file-mode","0600","-I",str(tty),"-l",str(log)]
    client=None
    proc=None
    readings=[]
    try:
        # Dedicated process, dedicated socket, no Moonraker connection, no G-code sent.
        with (root/"console.log").open("w") as console:
            proc=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=console,
                                  stderr=subprocess.STDOUT,start_new_session=True)
            deadline=time.monotonic()+35
            while time.monotonic()<deadline and proc.poll() is None:
                if sock.exists():
                    try:
                        client=Client(sock)
                        break
                    except OSError:
                        pass
                time.sleep(.25)
            h.require(client is not None,"Private Klippy socket not created; see log")
            while time.monotonic()<deadline:
                info=client.request("info")
                h.require(info.get("process_id")==proc.pid and info.get("config_file")==str(cfg),
                          "Wrong private Klippy instance")
                state=info.get("state")
                if state=="ready":
                    break
                h.require(state=="startup","Klippy not ready: "+str(info.get("state_message"))[:300])
                time.sleep(.5)
            else:raise ValueError("Timed out waiting for sensor-only Klippy")
            time.sleep(2)
            for _ in range(10):
                h.require(proc.poll() is None and client.request("info").get("state")=="ready",
                          "Sensor-only Klippy left ready state")
                data=client.request("objects/query",{"objects":FIELDS})
                values=validate_status(data["status"])
                if ambient is not None:
                    h.require(all(abs(v-ambient)<=8 for v in values.values()),
                              "Reading differs from measured ambient by more than 8 C")
                readings.append(values)
                print(json.dumps(values),flush=True)
                time.sleep(1)
            for name in SENSOR_NAMES:
                values=[row[name] for row in readings]
                h.require(max(values)-min(values)<=3,"Cold reading unstable: "+name)
            return readings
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
        # Keep logs for troubleshooting, not an installed or reusable configuration.
        cfg.unlink(missing_ok=True)


def main():
    def interrupted(signum,frame):
        raise RuntimeError("Interrupted by operator or session signal")
    for sig in (signal.SIGTERM,signal.SIGHUP,signal.SIGINT):
        signal.signal(sig,interrupted)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase8a_report",type=Path)
    parser.add_argument("review_directory",type=Path)
    parser.add_argument("preflight_report",type=Path)
    parser.add_argument("--bench-isolated",action="store_true",help="All heater and motor outputs physically isolated")
    parser.add_argument("--independently-protected-supply",action="store_true",
                        help="Qualified verification of safe supply, independent of relay operation")
    parser.add_argument("--ambient-c",type=float,help="Optional independently measured ambient temperature")
    args=parser.parse_args()
    h.require(args.bench_isolated and args.independently_protected_supply,
              "Physical isolation and independently protected supply must be confirmed")
    h.require(args.ambient_c is None or math.isfinite(args.ambient_c) and 5<=args.ambient_c<=45,
              "Expected a measured ambient temperature between 5 and 45 C")
    source_guard()
    text,sha=load_review(args.phase8a_report,args.review_directory,args.preflight_report)
    native=materialize(text)
    source_guard()
    root=Path(tempfile.mkdtemp(prefix="ratos-8b-",dir=i.HOME))
    out=root/"phase8b-audit.json"
    print("Private sensor session:",root,flush=True)
    data={"stage":"phase8b-cold-sensor-observation","phase8a_sha256":sha,
          "operator_confirmed_isolation_and_protected_supply":True,
          "relay_or_ups_configured":False,"heaters_or_motors_configured":False,
          "printer_config_activated":False,"operational":False,
          "full_mcu_protocol_tested":False,"physical_sensor_observation_passed":False}
    failed=None
    try:
        data["status_polls"]=observe(native,root,args.ambient_c)
        data["ambient_reference_c"]=args.ambient_c
        data["physical_sensor_observation_passed"]=True
    except Exception as exc:
        data["error"]=str(exc)[:500]
        failed=exc
    finally:
        data["requires_review_before_next_mcu_session"]=True
        with out.open("x") as f:json.dump(data,f,indent=2,allow_nan=False);f.write("\n")
        out.chmod(0o600)
        print("Phase 8B report:",out,flush=True)
        print("Temporary instance stopped; MCUs may retain sensor-only configuration until reset.",flush=True)
    if failed:raise failed

if __name__=="__main__":
    try:main()
    except Exception as exc:raise SystemExit("Phase 8B stopped: "+str(exc)) from exc
