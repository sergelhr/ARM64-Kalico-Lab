#!/usr/bin/env python3
"""Supervised cold fan-only commissioning. Only three fixed fan outputs are allowed."""
import argparse
import configparser
import json
import math
import os
from pathlib import Path
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"phase8c"))
import check_switch as c
b=c.b
a=b.a
i=a.i
h=a.h
FANS={
 "part":{"pin":"toolboard_t0:PB0","enable_pin":"toolboard_t0:PB14","tachometer_pin":"^toolboard_t0:PA14",
         "tachometer_ppr":"2","tachometer_poll_interval":"0.0005","cycle_time":"0.00004","hardware_pwm":"False",
         "shutdown_speed":"0","max_power":"1.0"},
 "hotend":{"pin":"!toolboard_t0:PB15","tachometer_pin":"^toolboard_t0:PB12","tachometer_ppr":"2",
           "tachometer_poll_interval":"0.0005","cycle_time":"0.0001","hardware_pwm":"False",
           "shutdown_speed":"0","max_power":"0.5"},
 "controller":{"pin":"PF6","initial_speed":"1.0","shutdown_speed":"1.0","max_power":"1.0"},
}
LEVELS={"part":(1.,.6,1.,0.),"hotend":(1.,.8,1.,0.),"controller":(1.,)}
SOURCES={"part":"fan","hotend":"heater_fan toolhead_cooling_fan","controller":"controller_fan controller_fan"}


def verify_switch(raw,axis,prior_sha):
    report=json.loads(raw)
    h.require(report.get("stage")=="phase8c-physical-switch-review" and
              report.get("axis")==axis and report.get("pin")==c.PINS[axis] and
              report.get("phase8b_sha256")==prior_sha and report.get("switch_transitions_passed") is True
              and report.get("operational") is False and report.get("printer_config_activated") is False
              and report.get("fan_control_enabled") is False,"Expected passed input-only report: "+axis)
    result=c.evaluate(report["status_polls"])
    h.require(result["generated_polarity_matches_pressed"] is True,"Endstop polarity needs review: "+axis)


def derive(cfg,serials):
    i.reviewed_fan_pin_inventory(cfg)
    # Verify even inherited values changed for this bench: hotend original 25 kHz,
    # full max duty, full fault duty. Do NOT activate those original settings.
    groups=h.aliases(cfg)
    for name,section in SOURCES.items():
        expected=FANS[name].copy()
        if name=="hotend":expected.update(cycle_time="0.00004",max_power="1",shutdown_speed="1")
        if name=="controller":
            expected={"pin":"PF6"}
        for k,v in expected.items():
            raw=h.get(cfg,section,k)
            if k=="max_power" and raw is None:raw="1.0"
            if k=="hardware_pwm" and raw is None:raw="False"
            if k.endswith("pin"):
                raw=h.normalize_pin(raw,groups)
                if name=="controller":raw=raw.removeprefix("mcu:") if raw else raw
            h.require(h.equivalent(raw,v),"Candidate fan option changed: "+section+"."+k)
    return render(serials)


def render(serials):
    h.require(serials=={s:h.BY_ID[s] for s in b.BOARDS},"Unexpected MCU identities")
    lines=["# Temporary cold fan test","[mcu]","serial: "+serials["mcu"],"",
           "[mcu toolboard_t0]","serial: "+serials["mcu toolboard_t0"],"",
           "[printer]","kinematics: none","max_velocity: 1","max_accel: 1",""]
    for name,opts in FANS.items():
        lines.append("[fan_generic bench_"+name+"]")
        lines.extend(f"{k}: {v}" for k,v in opts.items());lines.append("")
    return "\n".join(lines)+"\n"


def verify_config(text):
    cfg=configparser.RawConfigParser(strict=True);cfg.read_string(text)
    allowed={"mcu":{"serial":h.BY_ID["mcu"]},
             "mcu toolboard_t0":{"serial":h.BY_ID["mcu toolboard_t0"]},
             "printer":{"kinematics":"none","max_velocity":"1","max_accel":"1"}}
    allowed.update({"fan_generic bench_"+name:opts for name,opts in FANS.items()})
    h.require({s:dict(cfg.items(s)) for s in cfg.sections()}==allowed,
              "Temporary configuration outside fan-only allowlist")


class SocketLost(OSError):pass


class FanClient(b.Client):
    """Fixed command and query allowlist; no arbitrary G-code argument."""
    def _rpc(self,method,params):
        self.id+=1
        self.socket.sendall(json.dumps({"id":self.id,"method":method,"params":params}).encode()+b"\x03")
        while b"\x03" not in self.buffer:
            chunk=self.socket.recv(65536)
            if not chunk:raise SocketLost("Private Klippy socket closed")
            self.buffer+=chunk
            h.require(len(self.buffer)<1048576,"Oversized Klippy response")
        raw,self.buffer=self.buffer.split(b"\x03",1)
        message=json.loads(raw)
        h.require(message.get("id")==self.id and "error" not in message and
                  isinstance(message.get("result"),dict),"Klippy API error: "+str(message)[:300])
        return message["result"]
    def request(self,method,params=None):
        h.require(method in ("info","objects/query"),"Only observation requests here")
        return self._rpc(method,params or {})
    def set_fan(self,name,speed):
        h.require(name in LEVELS and type(speed) in (float,int) and speed in LEVELS[name],
                  "Fan name/speed outside commissioning allowlist")
        return self._rpc("gcode/script",{"script":f"SET_FAN_SPEED FAN=bench_{name} SPEED={float(speed):.2f}"})


def reconnect_expected(log):
    try:text=log.read_text(errors="replace")[-200000:]
    except OSError:return False
    return ("Attempting automated MCU" in text and "restart: CRC mismatch" in text
            and "reset command" in text)


def wait_ready(proc,sock,cfg,log,record,client_factory=None):
    # Native Klippy restarts in the same process after a changed MCU config.
    # Reconnect once ONLY during startup and ONLY after logged CRC restart.
    client_factory = client_factory or FanClient
    deadline=time.monotonic()+65
    client=None
    restarted=False
    try:
        while time.monotonic()<deadline and proc.poll() is None:
            if client is None:
                if not sock.exists():time.sleep(.25);continue
                try:client=client_factory(sock)
                except OSError:time.sleep(.25);continue
            try:info=client.request("info")
            except OSError:
                client.close();client=None
                h.require(not restarted,"Unexpected second startup socket loss")
                until=time.monotonic()+3
                while time.monotonic()<until and not reconnect_expected(log):time.sleep(.2)
                h.require(reconnect_expected(log),"Socket closed without logged native CRC restart")
                restarted=True;record["native_crc_reconnects"]=1
                print("Expected native MCU CRC restart; waiting for private API to reconnect.",flush=True)
                time.sleep(2)
                continue
            h.require(info.get("process_id")==proc.pid and info.get("config_file")==str(cfg),
                      "Wrong private Klippy instance")
            if info.get("state")=="ready":return client
            h.require(info.get("state")=="startup","Klippy not ready: "+str(info.get("state_message"))[:300])
            time.sleep(.5)
        raise ValueError("Timed out waiting for private fan-only Klippy")
    except Exception:
        if client is not None:client.close()
        raise


def status(client,proc):
    h.require(proc.poll() is None and client.request("info").get("state")=="ready",
              "Fan-only Klippy left ready state")
    fields={s:["app","mcu_version","mcu_constants"] for s in b.BOARDS}
    fields.update({"fan_generic bench_"+name:["value","power","rpm"] for name in FANS})
    data=client.request("objects/query",{"objects":fields})["status"]
    for board,chip in zip(b.BOARDS,("stm32h723xx","stm32f072xb")):
        mcu=data[board]
        h.require(mcu["app"]=="Kalico" and mcu["mcu_version"]==b.VERSION and
                  mcu["mcu_constants"]["MCU"]==chip,"Unexpected firmware: "+board)
    return {name:data["fan_generic bench_"+name] for name in FANS}


def sample(fan,requested,row):
    expected=requested*float(FANS[fan]["max_power"])
    for k,target in (("value",requested),("power",expected)):
        v=row[k]
        h.require(type(v) in (float,int) and math.isfinite(v) and abs(v-target)<=.02,
                  f"{fan}: unexpected {k} at requested speed {requested}")
    rpm=row["rpm"]
    if fan=="controller":h.require(rpm is None,"Unexpected controller tachometer")
    else:h.require(type(rpm) in (float,int) and math.isfinite(rpm) and 0<=rpm<30000,
                   f"{fan}: invalid tachometer RPM")
    return rpm


def summarize(steps):
    result={}
    for fan in ("part","hotend"):
        rows=steps[fan]
        h.require(len(rows)==4 and [r["requested"] for r in rows]==list(LEVELS[fan]),
                  "Incomplete fan sweep: "+fan)
        med=[statistics.median(r["rpm_polls"]) for r in rows]
        h.require(len(rows[0]["rpm_polls"])==3 and len(rows[1]["rpm_polls"])==3 and
                  len(rows[2]["rpm_polls"])==3 and len(rows[3]["rpm_polls"])==3,"Missing RPM polls")
        # No retry at increased voltage, particularly with an unknown hotend rating.
        result[fan]={"median_rpm":med,"tachometer_rotation_seen":all(v>0 for v in med[:3]),
                     "lower_speed_response_seen":min(med[0],med[2])-med[1]>max(50.,.05*min(med[0],med[2])),
                     "zero_command_rpm":med[3]}
    return result


def observe(text,root,record):
    verify_config(text)
    cfg=root/"fans.cfg";sock=root/"api.sock";log=root/"klippy.log";tty=root/"tty"
    cfg.write_text(text);cfg.chmod(0o600)
    command=[sys.executable,str(i.KALICO/"klippy/klippy.py"),str(cfg),
             "-a",str(sock),"--api-server-file-mode","0600","-I",str(tty),"-l",str(log)]
    client=None;proc=None;ready=False
    try:
        with (root/"console.log").open("w") as console:
            proc=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=console,stderr=subprocess.STDOUT,
                                  start_new_session=True)
            client=wait_ready(proc,sock,cfg,log,record);ready=True
            client.set_fan("controller",1.)
            time.sleep(3)
            sample("controller",1.,status(client,proc)["controller"])
            print("Controller fan requested at 100%; confirm visually that it is spinning.",flush=True)
            for fan in ("part","hotend"):
                for speed in LEVELS[fan]:
                    client.set_fan(fan,speed)
                    print(f"{fan}: requested {speed*100:.0f}%, duty {speed*float(FANS[fan]['max_power'])*100:.0f}%",flush=True)
                    time.sleep(4 if speed else 6)
                    row={"requested":speed,"expected_duty":speed*float(FANS[fan]["max_power"]),"rpm_polls":[]}
                    record["steps"][fan].append(row)
                    for _ in range(3):
                        observed=status(client,proc)
                        sample("controller",1.,observed["controller"])
                        rpm=sample(fan,speed,observed[fan]);row["rpm_polls"].append(rpm)
                        print(f"{fan}: {rpm:.0f} RPM",flush=True)
                        time.sleep(1.1)
                    if speed>0 and statistics.median(row["rpm_polls"])<=0:
                        client.set_fan(fan,0.)
                        raise ValueError(f"{fan}: no tachometer rotation at authorized duty; stopped, do not increase voltage")
            record["fan_observations"]=summarize(record["steps"])
    finally:
        if ready and client is not None and proc is not None and proc.poll() is None:
            # Best-effort cleanup within the same private session. No reconnect on active failure.
            try:
                if client.request("info").get("state")=="ready":
                    for fan in ("part","hotend"):client.set_fan(fan,0.)
                    client.set_fan("controller",1.)
                    time.sleep(1)
            except Exception:
                record["cleanup_fan_commands_failed"]=True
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
    for name in ("review_directory","preflight_report","phase8a_report","phase8b_report","x_report","y_report"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--bench-isolated",action="store_true")
    parser.add_argument("--independently-protected-supply",action="store_true")
    parser.add_argument("--fan-power-wiring-verified",action="store_true",
                        help="Part/controller ratings, jumpers and fan wiring confirmed; hotend capped at 0.5")
    args=parser.parse_args()
    h.require(args.bench_isolated and args.independently_protected_supply and args.fan_power_wiring_verified,
              "Confirm isolated heaters/motors, protected supply and correct fan voltage/wiring")
    def interrupted(signum,frame):raise RuntimeError("Interrupted")
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,interrupted)
    b.source_guard()
    _,sha=b.load_review(args.phase8a_report,args.review_directory,args.preflight_report)
    d=a.private_path(args.phase8b_report.parent,"ratos-8b-",True)
    h.require(args.phase8b_report.name=="phase8b-audit.json" and args.phase8b_report.stat().st_uid==os.getuid(),
              "Wrong Phase 8B artifact")
    raw=i.read_bounded(d/args.phase8b_report.name);c.verify_8b(json.loads(raw),sha)
    for axis,path in (("x",args.x_report),("y",args.y_report)):
        d=a.private_path(path.parent,"ratos-8c-"+axis+"-",True)
        h.require(path.name=="phase8c-audit.json" and path.stat().st_uid==os.getuid(),"Wrong switch report")
        verify_switch(i.read_bounded(d/path.name),axis,i.sha(raw))
    bundle,audit,_,_=a.j.verify_review(args.review_directory)
    cfg,seen=h.parse(i.REPO,i.KALICO,h.validate_bundle(bundle))
    h.require(seen==audit["include_sha256"],"Template tree changed")
    text=derive(cfg,c.endpoints());verify_config(text)
    b.source_guard()
    root=Path(tempfile.mkdtemp(prefix="ratos-8c2-fan-",dir=i.HOME))
    out=root/"phase8c2-audit.json"
    print("Private fan session:",root,flush=True)
    data={"stage":"phase8c2-fan-observation","phase8b_sha256":i.sha(raw),"hotend_max_power":0.5,
          "hotend_cycle_time":.0001,"hotend_fault_duty":0.,"hotend_rated_voltage_verified":False,
          "native_crc_reconnects":0,"steps":{"part":[],"hotend":[]},"controller_tachometer_configured":False,
          "fan_sweep_completed":False,"heaters_or_motors_configured":False,"relay_or_ups_configured":False,
          "printer_config_activated":False,"operational":False}
    failed=None
    try:
        observe(text,root,data);data["fan_sweep_completed"]=True
    except Exception as exc:
        failed=exc;data["error"]=str(exc)[:500]
    finally:
        with out.open("x") as f:json.dump(data,f,indent=2,allow_nan=False);f.write("\n")
        out.chmod(0o600)
        print("Phase 8C2 report:",out,flush=True)
        print("Temporary instance stopped; confirm fans and power are in a safe state.",flush=True)
    if failed:raise failed

if __name__=="__main__":
    try:main()
    except Exception as exc:raise SystemExit("Phase 8C2 stopped: "+str(exc)) from exc
