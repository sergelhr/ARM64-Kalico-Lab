#!/usr/bin/env python3
"""Offline TMC pin-map and native UART framing review; never opens a serial port."""
import argparse
import ast
import configparser
from contextlib import nullcontext
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"phase8c3"))
import check_filament as s
f=s.f
c=s.c
b=s.b
a=s.a
i=s.i
h=s.h
STAGE="phase8d1-offline-driver-review"
HASHES={
    "tmc_uart.py":"9d4004ea84727618075da6dfa27d7098e295b891e75feecec3517e9def7993dc",
    "tmc2208.py":"7075a57a8f4c5269765be520c61f0fce4bf8741903d048897bec16e59e5e5515",
    "tmc2209.py":"193be03ff86d22298d62db1c1a98e05f6b5ddcdc5ba564f8c94eebac0c5127a3",
    "tmc2240.py":"ff71f0dcbcd339886a70ee477dbf0e4d28987a82df876a5d18e346ee971ab50e",
}
# All pins are from the hash-verified generated candidate. These values
# are not commands and are never turned into a live config in this phase.
PINS={
    "stepper_x":("mcu:PC13","mcu:PE6","mcu:PE5","!mcu:PC14"),
    "stepper_x1":("mcu:PG14","mcu:PG13","mcu:PG12","!mcu:PG15"),
    "stepper_y":("mcu:PE3","mcu:PE2","!mcu:PE1","!mcu:PE4"),
    "stepper_y1":("mcu:PB5","mcu:PB4","mcu:PB3","!mcu:PB6"),
    "stepper_z":("mcu:PG10","mcu:PG9","!mcu:PD7","!mcu:PG11"),
    "stepper_z1":("mcu:PD5","mcu:PD4","!mcu:PD3","!mcu:PD6"),
    "stepper_z2":("mcu:PC6","mcu:PC7","!mcu:PC8","!mcu:PD2"),
    "extruder":("toolboard_t0:PC13","toolboard_t0:PB3","toolboard_t0:PB4","!toolboard_t0:PC14"),
}
READ_REGISTERS={
    "tmc2209":{"IFCNT":0x02,"IOIN":0x06,"GSTAT":0x01,"DRV_STATUS":0x6f},
    "tmc2240":{"IFCNT":0x02,"IOIN":0x04,"GSTAT":0x01,"DRV_STATUS":0x6f},
}
VERSIONS={"tmc2209":0x21,"tmc2240":0x40}


def derive(cfg):
    groups=h.aliases(cfg)
    rows={}
    expected={"tmc2209 "+name for name in PINS if name!="extruder"}|{"tmc2240 extruder"}
    actual={x for x in cfg.sections() if x.startswith("tmc")}
    h.require(actual==expected,"Unexpected TMC sections: "+str(actual^expected))
    for name,pins in PINS.items():
        kind="tmc2240" if name=="extruder" else "tmc2209"
        section=kind+" "+name
        actual_pins=tuple(h.normalize_pin(h.get(cfg,ss,k),groups)
                          for ss,k in [(section,"uart_pin"),(name,"step_pin"),(name,"dir_pin"),(name,"enable_pin")])
        h.require(actual_pins==pins,"Driver pin mismatch: "+name)
        h.require(cfg.getint(section,"uart_address",fallback=0)==0 and
                  h.get(cfg,section,"tx_pin") is None and h.get(cfg,section,"select_pins") is None,
                  "Unexpected UART address, TX pin or mux: "+name)
        h.require(cfg.getint(name,"microsteps")==64 and cfg.getfloat(section,"run_current")==
                  (.707 if name=="extruder" else 1.1),
                  "Motion configuration changed: "+name)
        if name=="extruder":
            h.require(cfg.getfloat(section,"rref")==12000.,"Unexpected TMC2240 rref")
        else:
            h.require(cfg.getfloat(section,"sense_resistor")==.11,"Unexpected sense resistor")
        rows[name]={"driver":kind,"uart_pin":pins[0],"step_pin":pins[1],"dir_pin":pins[2],
                    "enable_pin":pins[3],"uart_address":0,"review_candidate_run_current_a":cfg.getfloat(section,"run_current"),
                    "review_candidate_microsteps":64,"expected_ioin_version":VERSIONS[kind]}
    allpins=[p.lstrip("!^~") for pins in PINS.values() for p in pins]
    h.require(len(allpins)==len(set(allpins))==32,"Driver pin collision")
    # Other current configuration sections can reference the same pin via aliases,
    # including a heater or fan; only explicit pin-valued options are considered here.
    import re
    owners={p:[] for p in allpins}
    for sec in cfg.sections():
        if sec=="board_pins" or sec.startswith("board_pins "):continue
        for opt,val in cfg.items(sec):
            if opt not in ("pin","pins") and not opt.endswith(("_pin","_pins")):continue
            for token in re.split(r"[,\s]+",val.strip()):
                normalized=h.normalize_pin(token,groups,polarity=False)
                if normalized in owners:owners[normalized].append(sec+"."+opt)
    for name,r in rows.items():
        for key in ("uart_pin","step_pin","dir_pin","enable_pin"):
            owner=(r["driver"]+" "+name if key=="uart_pin" else name)+"."+key
            pin=r[key].lstrip("!^~")
            h.require(owners[pin]==[owner],"Unexpected pin ownership: "+pin+" "+str(owners[pin]))
    return rows


def filament_evidence(raw,prior_sha,fan_sha):
    report=json.loads(raw)
    h.require(report.get("stage")=="phase8c3-smart-sensor-input-review" and
              report.get("phase8b_sha256")==prior_sha and report.get("phase8c2_sha256")==fan_sha
              and report.get("pins")==s.PINS,"Wrong filament report")
    for flag in ("runout_macros_tested","tangle_detection_tested","heaters_or_motors_configured",
                 "fan_control_enabled","relay_or_ups_configured","printer_config_activated","operational"):
        h.require(report.get(flag) is False,"Unexpected prior state: "+flag)
    rows=report.get("status_polls",[])
    h.require(len(rows)==len(s.STEPS),"Incomplete filament observations")
    for row,(label,_,_) in zip(rows,s.STEPS):
        h.require(row.get("instruction")==label and len(row["samples"])>=10,
                  "Wrong observation sequence")
        h.require(all(set(sample)==set(s.PINS) and all(v in ("PRESSED","RELEASED") for v in sample.values())
                      for sample in row["samples"]),"Invalid input observations")
    full=report.get("input_test_passed")
    h.require(type(full) is bool,"Missing strict test result")
    try:s.evaluate(rows);strict=True
    except ValueError:strict=False
    h.require(strict==full,"Strict audit result inconsistent")
    if not strict:
        # Owner accepted the observed functional signals, not a strict pass.
        # Require the second insertion/removal and second button pulse,
        # with stable matching presence and subsequent released state.
        h.require(all(sample==s.expected(False,False) for sample in rows[0]["samples"][-5:]) and
                  all(sample==s.expected(True,False) for sample in rows[7]["samples"][-5:]) and
                  all(sample==s.expected(False,False) for sample in rows[8]["samples"][-5:]) and
                  all(sample["filament"]=="PRESSED" for sample in rows[4]["samples"]) and
                  any(sample["unload"]=="PRESSED" for sample in rows[4]["samples"]) and
                  all(sample==s.expected(True,False) for sample in rows[5]["samples"][-5:]),
                  "Partial evidence does not establish both input transitions")
    return {"strict_sequence_passed":strict,"functional_input_transitions_observed":True,
            "owner_accepted_continuation":True,"runout_tangle_macros_tested":False}


def registers_from_source(path):
    tree=ast.parse(path.read_text())
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="Registers" for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError("No literal native register map: "+str(path))


def crc8(data):
    crc=0
    for byte in data:
        for bit in range(8):
            top=((crc>>7)&1)^((byte>>bit)&1)
            crc=((crc<<1)&255)^(7 if top else 0)
    return crc


def serial_frame(payload):
    """Independent 8N1 encoding, with per-byte serial start and stop bits."""
    bits=[]
    for byte in payload:
        bits.extend([0]+[(byte>>bit)&1 for bit in range(8)]+[1])
    return bytes(sum(b<<j for j,b in enumerate(bits[k:k+8])) for k in range(0,len(bits),8))


class FakeQuery:
    def __init__(self,regmap,version,corrupt=False):
        self.map=regmap;self.version=version;self.corrupt=corrupt;self.requests=[]
    def send(self,args):
        oid,frame,count=args
        h.require(oid==19 and count==10,"Only UART read requests allowed")
        for reg,number in self.map.items():
            body=bytes((0xf5,0,number))
            if frame==serial_frame(body+bytes((crc8(body),))):
                value={"IOIN":self.version<<24,"IFCNT":17,"GSTAT":1,"DRV_STATUS":0x80000000}[reg]
                reply=bytes((0x05,0xff,number))+value.to_bytes(4,"big")
                data=serial_frame(reply+bytes((crc8(reply),)))
                if self.corrupt:data=data[:-1]+bytes((data[-1]^1,))
                self.requests.append(reg)
                return {"read":bytearray(data),"#receive_time":1.0}
        raise ValueError("Unexpected register or write frame")


def simulate_module(native):
    results={}
    for kind,regmap in READ_REGISTERS.items():
        bitbang=native.MCU_TMC_uart_bitbang.__new__(native.MCU_TMC_uart_bitbang)
        bitbang.analog_mux=None;bitbang.oid=19
        fake=FakeQuery(regmap,VERSIONS[kind])
        bitbang.tmcuart_send_cmd=fake
        reader=native.MCU_TMC_uart.__new__(native.MCU_TMC_uart)
        reader.name=kind;reader.printer=SimpleNamespace(get_start_args=lambda:{},command_error=ValueError)
        reader.name_to_reg=regmap;reader.addr=0;reader.instance_id=None;reader.mcu_uart=bitbang
        reader.mutex=nullcontext()
        before=reader.get_register("IFCNT")
        version=reader.get_register("IOIN")>>24
        flags=reader.get_register("GSTAT")
        status=reader.get_register("DRV_STATUS")
        after=reader.get_register("IFCNT")
        h.require(before==after==17 and version==VERSIONS[kind] and flags==1 and status==0x80000000,
                  "Native mocked read failed")
        h.require(fake.requests==["IFCNT","IOIN","GSTAT","DRV_STATUS","IFCNT"],"Unexpected UART activity")
        bad=FakeQuery(regmap,VERSIONS[kind],corrupt=True)
        bitbang.tmcuart_send_cmd=bad
        try:reader.get_register("IOIN")
        except ValueError as err:
            h.require("Unable to read tmc uart" in str(err) and bad.requests==["IOIN"]*5,
                      "Unexpected corrupt frame handling")
        else:raise ValueError("Native UART reader accepted corrupt response")
        results[kind]={"synthetic_ioin_version":version,"synthetic_ifcnt_unchanged":True,
                       "read_frames_only":True,"corrupt_response_rejected_after_five_attempts":True}
    return results


def simulate(kalico):
    extras=Path(kalico)/"klippy/extras"
    for filename,digest in HASHES.items():
        h.require(i.sha((extras/filename).read_bytes())==digest,"Native driver source mismatch: "+filename)
    maps={"tmc2209":registers_from_source(extras/"tmc2208.py"),
          "tmc2240":registers_from_source(extras/"tmc2240.py")}
    for kind,regmap in READ_REGISTERS.items():
        h.require(all(maps[kind][reg]==addr for reg,addr in regmap.items()),"Native register map mismatch")
    spec=importlib.util.spec_from_file_location("phase8d_uart_native",extras/"tmc_uart.py")
    native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)
    return {"source_sha256":HASHES,"results":simulate_module(native),"physical_io":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("review_directory","preflight_report","phase8a_report","phase8b_report","fan_report","filament_report"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    i.guard()
    _,sha=b.load_review(args.phase8a_report,args.review_directory,args.preflight_report)
    raw=s.report_bytes(args.phase8b_report,"ratos-8b-","phase8b-audit.json")
    c.verify_8b(json.loads(raw),sha)
    fan_raw=s.report_bytes(args.fan_report,"ratos-8c2-fan-","phase8c2-audit.json")
    f_result=s.verify_fan(fan_raw,i.sha(raw))
    fil_raw=s.report_bytes(args.filament_report,"ratos-8c3-filament-","phase8c3-audit.json")
    filament=filament_evidence(fil_raw,i.sha(raw),i.sha(fan_raw))
    candidate,audit,candidate_raw,_=a.j.verify_review(args.review_directory)
    cfg,seen=h.parse(i.REPO,i.KALICO,h.validate_bundle(candidate))
    h.require(seen==audit["include_sha256"],"Template tree changed")
    drivers=derive(cfg)
    result=simulate(i.KALICO)
    i.guard()
    root=Path(tempfile.mkdtemp(prefix="ratos-phase8d1-review-",dir=i.HOME))
    out=root/"phase8d1-audit.json"
    data={"stage":STAGE,"candidate_sha256":i.sha(candidate_raw),"phase8c3_sha256":i.sha(fil_raw),
          "phase8c3_evidence":filament,"driver_inventory":drivers,
          "owner_reported_all_seven_tmc2209_installed":True,
          "owner_reported_some_heater_or_motor_outputs_connected":True,
          "native_uart_simulation":result,"hardware_tested":False,"physical_driver_communication_tested":False,
          "physical_connection_authorized":False,"driver_register_writes":0,"printer_config_activated":False,
          "operational":False}
    with out.open("x") as file:json.dump(data,file,indent=2,allow_nan=False);file.write("\n")
    out.chmod(0o600)
    print("Phase 8D1 offline driver review:",out)
    print("8/8 driver pin maps verified; native UART framing and CRC simulation passed.")
    print("Physical UART test deferred: some motor/heater outputs are connected. No device I/O.")

if __name__=="__main__":
    try:main()
    except Exception as exc:raise SystemExit("Phase 8D1 blocked: "+str(exc)) from exc
