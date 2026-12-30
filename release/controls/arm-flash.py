#!/usr/bin/env python3
"""Root-only, one-shot firmware authorization. Automatic USB for Orbitool O2s only."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import socket
import stat
import struct
import subprocess
import tempfile
import time
import sys

# Installed alongside the root-owned compiler, not in the writable checkout.
sys.path.insert(0, "/usr/local/share/ratos-kalico-controls")

DFU = "/usr/bin/dfu-util"
BASE = "/var/lib/ratos-kalico-preview/data/firmware"
RUNDIR = Path("/run/ratos-kalico-flash")
BOARDS = {
    "btt-manta-m8p-20": (0x08020000, 512*1024),
    "ldo-orbitool-o2s-t0": (0x08000000, 128*1024),
}


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def inactive():
    r = subprocess.run(["/usr/bin/systemctl","show","-p","ActiveState","--value","klipper.service"],
                       check=True,capture_output=True,text=True,timeout=10)
    require(r.stdout.strip()=="inactive", "Stop Klipper explicitly before USB firmware operations")
    # Also refuse a manually started/private Klippy, not just the system unit.
    for proc in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args=proc.read_bytes().split(b"\0")
        except OSError:
            continue
        require(not any(a == b"klippy.py" or a.endswith(b"/klippy.py") for a in args),
                "A separate Klippy process still owns the printer")


def identify(text, board, path):
    """Only exactly one DFU device, alt 0 with matching full internal flash map."""
    entries=[]
    for line in text.splitlines():
        if "Found DFU:" not in line:
            continue
        m=re.search(r'Found DFU: \[([0-9a-fA-F:]+)\].*?path="([^"]+)".*?alt=(\d+),\s*name="([^"]*)",\s*serial="([^"]*)"',line)
        require(m is not None, "Unrecognized dfu-util listing")
        entries.append(m.groups())
    identities={(vid.lower(),dev,serial) for vid,dev,alt,name,serial in entries}
    require(len(identities)==1, "Exactly one DFU device must be enumerated")
    vid,dev,serial=next(iter(identities))
    require(vid=="0483:df11" and dev==path and re.fullmatch(r"[A-Za-z0-9_-]{1,80}",serial),
            "DFU device path or serial does not match")
    maps=[name for _,_,alt,name,_ in entries if alt=="0"]
    require(len(maps)==1, "Expected exactly one alt-0 flash map")
    m=re.fullmatch(r"@Internal Flash\s*/0x08000000/\s*(.+)", maps[0], re.I)
    require(m is not None, "Unknown internal flash map")
    size=0
    for desc in m.group(1).split(","):
        match=re.fullmatch(r"\s*(\d+)\s*\*\s*(\d+)\s*([BKM])([a-g])\s*",desc,re.I)
        require(match is not None and match[4].lower()=="g", "Unexpected non-R/W/erase flash segment")
        size+=int(match[1])*int(match[2])*{"B":1,"K":1024,"M":1024**2}[match[3].upper()]
    # H723 xE/xG have 512 KiB / 1024 KiB internal flash (ST DS13313).
    # Retain the conservative 512 KiB candidate size bound and fixed 128 KiB
    # bootloader offset. Only permit the two documented complete flash maps.
    capacities = (512*1024, 1024*1024) if board == "btt-manta-m8p-20" else (BOARDS[board][1],)
    require(size in capacities, f"Flash capacity does not match the selected board: {size//1024} KiB; expected " +
            " or ".join(str(capacity//1024) for capacity in capacities) + " KiB")
    return serial


def scan(board,path):
    r=subprocess.run([DFU,"-l"],check=True,capture_output=True,text=True,timeout=10)
    return identify(r.stdout+"\n"+r.stderr,board,path)


def read_file(board,filename,uid,min_size,max_size):
    # Walk through directory descriptors, never follow attacker-controlled links.
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
    fd=os.open("/",flags)
    try:
        for component in (BASE+"/"+board).strip("/").split("/"):
            nxt=os.open(component,flags,dir_fd=fd)
            os.close(fd);fd=nxt
        f=os.open(filename,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        try:
            st=os.fstat(f)
            require(stat.S_ISREG(st.st_mode) and st.st_uid==uid and min_size<=st.st_size<=max_size,"Invalid candidate file")
            with os.fdopen(f,"rb",closefd=False) as stream:
                raw=stream.read(max_size+1)
            require(len(raw)==st.st_size,"Candidate size changed")
            return raw
        finally:
            os.close(f)
    finally:
        os.close(fd)


def read_candidate(board,sha,uid):
    address,capacity=BOARDS[board]
    raw=read_file(board,"klipper.bin",uid,1024,capacity-(address-0x08000000))
    require(hashlib.sha256(raw).hexdigest()==sha,"Candidate hash changed")
    return raw


def recv_request(conn):
    buf=b""
    while b"\n" not in buf and len(buf)<=512:
        chunk=conn.recv(512)
        if not chunk: break
        buf+=chunk
    require(len(buf)<=512 and buf.endswith(b"\n") and buf.count(b"\n")==1,"Invalid request")
    data=json.loads(buf)
    require(isinstance(data,dict) and set(data)=={"board","sha256"},"Invalid request fields")
    return data


def main():
    import usb_toolboard as usb
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board",choices=BOARDS)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dfu-path")
    mode.add_argument("--auto-usb",action="store_true")
    mode.add_argument("--identify-only",action="store_true")
    parser.add_argument("--sha256")
    parser.add_argument("--heaters-and-motors-isolated",action="store_true",required=True)
    parser.add_argument("--relay-isolated",action="store_true",required=True)
    args=parser.parse_args()
    require(os.geteuid()==0,"Run this command with sudo in the attended Pi terminal")
    require(not args.auto_usb or args.board==usb.BOARD,"Automatic USB is supported only for Orbitool O2s")
    require(args.dfu_path is None or args.board!=usb.BOARD,"Orbitool wizard supports automatic USB only")
    require(args.dfu_path is None or re.fullmatch(r"[0-9]+-[0-9]+(?:\.[0-9]+)*",args.dfu_path),"Invalid DFU path")
    require(args.identify_only or re.fullmatch(r"[0-9a-f]{64}",args.sha256 or ""),"Invalid firmware hash")
    pi=pwd.getpwnam("pi")
    inactive()
    # Copy the user-approved exact bytes to a root-only file before arming.
    os.umask(0o077)
    RUNDIR.mkdir(mode=0o750,exist_ok=True)
    require(RUNDIR.is_dir() and not RUNDIR.is_symlink() and RUNDIR.stat().st_uid==0,"Unsafe run directory")
    os.chown(RUNDIR,0,pi.pw_gid)
    os.chmod(RUNDIR,0o750)
    lock=os.open(RUNDIR/"lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if args.identify_only:
        print(json.dumps(usb.probe(args.board,inactive),indent=2))
        return
    if args.auto_usb:
        usb.no_dfu()
        prior=usb.probe(args.board,inactive)
        print(json.dumps(prior,indent=2),flush=True)
        runtime=usb.runtime_identity(args.board)
        path=runtime[1]
        serial=None
    else:
        path=args.dfu_path
        serial=scan(args.board,path)
    raw=read_candidate(args.board,args.sha256,pi.pw_uid)
    if args.auto_usb:
        dictionary=read_file(args.board,"klipper.dict",pi.pw_uid,1024,256*1024)
        expected_dictionary=hashlib.sha256(dictionary).hexdigest()
        d=json.loads(dictionary)
        require(d["config"]["MCU"]=="stm32f072xb" and
                usb.PIN.startswith(re.search(r"-g([0-9a-f]{7,40})$",d["version"])[1]),
                "Candidate dictionary does not match the pinned toolboard")
        if prior["app"]=="Kalico" and prior["dictionary_sha256"]==expected_dictionary:
            print("Toolboard already reports the matching Kalico dictionary. No flash needed.",flush=True)
            return
    name=RUNDIR/"control.sock"
    if name.exists() or name.is_symlink():
        require(stat.S_ISSOCK(name.lstat().st_mode),"Unexpected socket path")
        name.unlink()
    with tempfile.TemporaryDirectory(prefix="ratos-dfu-") as temp:
        binary=Path(temp)/"approved.bin"
        binary.write_bytes(raw)
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
            try:
                listener.bind(str(name))
                os.chown(name,0,pi.pw_gid)
                os.chmod(name,0o660)
                listener.listen(1)
                listener.settimeout(120)
                flash_mode="automatic USB" if args.auto_usb else "manual DFU"
                print(f"ARMED for 120 seconds: {args.board}, path {path}, mode {flash_mode}, SHA256 {args.sha256}. Click Flash in the wizard.",flush=True)
                conn,_=listener.accept()
                with conn:
                    conn.settimeout(5)
                    try:
                        _,uid,_=struct.unpack("3i",conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                        require(uid==pi.pw_uid,"Wrong socket caller")
                        req=recv_request(conn)
                        require(req=={"board":args.board,"sha256":args.sha256},"Not the armed board/image")
                        inactive()
                        if args.auto_usb:
                            require(usb.runtime_identity(args.board)==runtime,"Toolboard USB identity changed since arming")
                            usb.no_dfu()
                            usb.enter_bootloader(runtime)
                            serial=usb.wait_dfu(args.board,path,identify)
                        else:
                            require(scan(args.board,path)==serial,"DFU device changed")
                        inactive()
                        require(scan(args.board,path)==serial,"DFU identity changed before write")
                        address,_=BOARDS[args.board]
                        # Native Kalico STM32 flash uses :leave and -R. Only
                        # automatic Orbitool mode returns to the application.
                        target=f"0x{address:08x}" + (":leave" if args.auto_usb else "")
                        cmd=[DFU,"-d",",0483:df11","-p",path,"-S",","+serial,"-a","0","-s",target,"-D",str(binary)]
                        if args.auto_usb:
                            cmd.insert(1,"-R")
                        print("Explicit firmware write started. Keep the printer isolated; do not interrupt.",flush=True)
                        result=subprocess.run(cmd,check=False,capture_output=True,text=True,timeout=100)
                        print(result.stdout+result.stderr,flush=True)
                        if args.auto_usb:
                            # Some STM32 ROM versions disconnect during leave.
                            # Only accept a complete download AND fresh MCU identity.
                            require(result.returncode==0 or "File downloaded successfully" in result.stdout+result.stderr,
                                    "USB download failed; inspect terminal before any retry")
                            usb.wait_runtime(args.board,path)
                            report=usb.probe(args.board,inactive)
                            require(report["app"]=="Kalico" and report["source_commit_matches"] is True and report["dictionary_sha256"]==expected_dictionary,
                                    "Toolboard returned but installed Kalico source or firmware dictionary does not match")
                            msg="Automatic USB write completed; toolboard reconnected and reports Kalico "+report["version"]+". Printer remains stopped."
                        else:
                            require(result.returncode==0,"DFU write failed; inspect terminal before any retry")
                            msg="DFU write completed. Leave the machine isolated; manually exit DFU and verify firmware before commissioning."
                        print(msg,flush=True)
                        outcome={"ok":True,"message":msg}
                    except Exception as exc:
                        print(str(exc),flush=True)
                        outcome={"ok":False,"message":str(exc)[:300]}
                    try:conn.sendall((json.dumps(outcome)+"\n").encode())
                    except OSError:pass
            finally:
                name.unlink(missing_ok=True)
    os.close(lock)


if __name__=="__main__":
    main()
