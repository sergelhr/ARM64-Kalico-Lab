#!/usr/bin/env python3
"""Catalogue-scoped socket broker. No arbitrary paths, shell, or blanket root make flash."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import pwd
import re
import socket
import struct
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
import flash_policy as policy
import usb_toolboard as transport
import catalogue_usb as usb
from catalogue import profile, LEGACY, require, validate_config, validate_dictionary, validate_artifact
legacy=importlib.import_module("o2s-broker")

def validate_request(data):
    require(isinstance(data,dict) and data.get("confirmed") is True,"Only explicitly confirmed catalogue requests are accepted")
    board=data.get("board")
    p=profile(board);action=data.get("action")
    if action=="identify":
        require(set(data)=={"action","board","confirmed"} and p["native_usb"],"No native USB identity method")
    elif action=="flash":
        require(set(data)=={"action","board","confirmed","sha256"} and isinstance(data["sha256"],str) and
                re.fullmatch(r"[a-f0-9]{64}",data["sha256"]) and p["method"]=="stm32-auto",
                "Automatic flash is not permitted for this board/method")
    else: raise ValueError("Unknown firmware operation")
    return p

def flash(board,sha,uid):
    p=profile(board);require(p["method"]=="stm32-auto","Not an automatic STM32 profile")
    if board in LEGACY: return legacy.flash(board,sha,uid)
    raw=policy.read_file(board,p["binary"],uid,1024,2*1024*1024)
    require(validate_artifact(board,raw)==sha,"Candidate hash changed")
    config=policy.read_file(board,"firmware.config",uid,128,64*1024)
    validate_config(board,config)
    dictionary=policy.read_file(board,"klipper.dict",uid,1024,256*1024)
    validate_dictionary(board,dictionary)
    require(p["initial_pins"]=="","Startup pins require board-specific commissioning")
    expected=hashlib.sha256(dictionary).hexdigest()
    prior_id=usb.runtime_identity(board)
    prior=usb.probe(board,policy.inactive)
    require(usb.runtime_identity(board)==prior_id,"Board changed during identification")
    if prior["app"]=="Kalico" and prior["source_commit_matches"] is True and prior["dictionary_sha256"]==expected:
        return {"message":"Installed Kalico dictionary already matches. No flash needed.","written":False}
    with tempfile.TemporaryDirectory(prefix="ratos-catalogue-") as tmp:
        binary=Path(tmp)/"approved.bin";binary.write_bytes(raw);os.chmod(binary,0o600)
        policy.inactive()
        require(usb.runtime_identity(board)==prior_id,"Board changed before firmware write")
        transport.no_dfu()
        transport.enter_bootloader(prior_id)
        port=prior_id[1];serial=usb.wait_dfu(board,port,len(raw))
        policy.inactive()
        require(usb.scan(board,port,len(raw))==serial,"DFU identity changed before write")
        cmd=[policy.DFU,"-R","-d",",0483:df11","-p",port,"-S",","+serial,"-a","0",
             "-s",f'0x{p["address"]:08x}:leave',"-D",str(binary)]
        r=subprocess.run(cmd,capture_output=True,text=True,timeout=100)
        print(r.stdout+r.stderr,file=sys.stderr,flush=True)
        require(r.returncode==0 or "File downloaded successfully" in r.stdout+r.stderr,
                "USB download failed. Inspect the controller before retrying.")
        usb.wait_runtime(board,port)
        report=usb.probe(board,policy.inactive)
        require(report["app"]=="Kalico" and report["source_commit_matches"] is True and
                report["dictionary_sha256"]==expected,"Returned firmware dictionary differs")
        return {"message":"Firmware written and verified: Kalico "+report["version"]+". Klipper remains stopped.","written":True}

def dispatch(data,uid):
    validate_request(data);board=data["board"]
    lock=legacy.acquire_lock()
    try:
        policy.inactive()
        if data["action"]=="identify":
            report=(transport if board in LEGACY else usb).probe(board,policy.inactive)
            return {"message":"Detected "+report["app"]+" "+report["version"]+".","written":False}
        return flash(board,data["sha256"],uid)
    finally: os.close(lock)

def main():
    require(os.geteuid()==0,"Root socket service only")
    os.umask(0o077);uid=pwd.getpwnam("pi").pw_uid
    with socket.socket(fileno=os.dup(0)) as conn:
        conn.settimeout(8)
        try:
            _,peer,_=struct.unpack("3i",conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            require(peer==uid,"Wrong socket caller")
            outcome={"ok":True,**dispatch(legacy.receive(conn),uid)}
        except Exception as exc:
            print("Catalogue firmware operation refused/failed:",str(exc),file=sys.stderr,flush=True)
            outcome={"ok":False,"message":str(exc)[:300]}
        try:
            conn.sendall((json.dumps(outcome)+"\n").encode());conn.shutdown(socket.SHUT_WR)
        except OSError: pass

if __name__=="__main__":main()
