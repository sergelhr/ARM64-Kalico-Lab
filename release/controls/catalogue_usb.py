"""USB identification and STM32 ROM map checks driven by the pinned catalogue."""
import datetime
import hashlib
import json
from pathlib import Path
import re
import socket
import stat
import subprocess
import time
from catalogue import profile, require, PIN
import usb_toolboard as transport

DEV=Path("/dev")
SYS=Path("/sys")

def runtime_identity(board):
    p=profile(board)
    require(p["native_usb"],"No native USB ACM identity for this board")
    expected=(p["vid"],p["pid"],board,p["mcu"])
    name=f'usb-Klipper_{p["mcu"]}_{board}-if00'
    byid=DEV/"serial/by-id"/name
    target=byid.resolve(strict=True)
    require(byid.is_symlink() and target.parent==DEV and re.fullmatch(r"ttyACM\d+",target.name)
            and stat.S_ISCHR(target.stat().st_mode),"Expected exact native USB ACM device")
    usb=(SYS/"class/tty"/target.name/"device").resolve(strict=True).parent
    require(re.fullmatch(r"\d+-\d+(?:\.\d+)*",usb.name),"Unknown physical USB port")
    def descriptors(path):
        return tuple((path/x).read_text().strip() for x in ("idVendor","idProduct","serial","product"))
    require(descriptors(usb)==expected,"USB descriptor mismatch")
    # Reject duplicate programmed serial identities even when udev picks one.
    matches=[]
    for device in (SYS/"bus/usb/devices").iterdir():
        if not re.fullmatch(r"\d+-\d+(?:\.\d+)*",device.name): continue
        try:
            if descriptors(device)==expected: matches.append(device.name)
        except OSError: continue
    require(matches==[usb.name],"Duplicate or ambiguous exact USB identity")
    alias=DEV/"RatOS"/board
    if alias.exists() or alias.is_symlink():
        require(alias.is_symlink() and alias.resolve(strict=True)==target,"Conflicting RatOS alias")
    return str(byid),usb.name,(usb/"devnum").read_text().strip(),target.stat().st_rdev

def probe(board,inactive):
    inactive()
    path=transport.REPORT/(board+".json")
    path.unlink(missing_ok=True)
    try:
        before=runtime_identity(board)
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
            conn.settimeout(65)
            conn.connect("/run/ratos-kalico-flash/identify.sock")
            conn.sendall((json.dumps({"action":"identify","board":board})+"\n").encode())
            raw=conn.makefile("rb").readline(65537)
        require(len(raw)<=65536 and raw.endswith(b"\n"),"Invalid identity worker reply")
        reply=json.loads(raw)
        require(reply.get("ok") is True,str(reply.get("message","Identity worker refused")))
        try: d=json.loads(reply["stdout"])
        except (ValueError,TypeError):
            raise ValueError("USB identification helper failed: "+str(reply.get("stderr",""))[-220:]) from None
        require(reply.get("returncode")==0 and d.get("status")=="identified",
                str(d.get("error","USB identification failed"))[:300])
        p=profile(board)
        require(d["board"]==board and d["host_commit"]==PIN and d["mcu"]==p["mcu"] and
                d["app"] in ("Klipper","Kalico") and isinstance(d["version"],str) and
                bool(re.fullmatch(r"[a-f0-9]{64}",d["dictionary_sha256"])),"Wrong firmware identity")
        inactive()
        require(runtime_identity(board)==before,"USB target changed during identification")
        d.update(checked_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 usb_port=before[1],source="attended-usb-identify")
        transport.write_report(board,d)
        return d
    except Exception as exc:
        transport.write_report(board,{"board":board,"host_commit":PIN,"status":"unavailable",
            "checked_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),"error":str(exc)[:300]})
        raise

def dfu_map(text,board,port,image_size):
    """Only one exact physical STM32 ROM, application aligned to erase pages."""
    p=profile(board)
    require(p["method"]=="stm32-auto","No automatic STM32 method for this board")
    entries=[]
    for line in text.splitlines():
        if "Found DFU:" not in line: continue
        m=re.search(r'Found DFU: \[([a-fA-F0-9:]+)\].*?path="([^"]+)".*?alt=(\d+),\s*name="([^"]*)",\s*serial="([^"]*)"',line)
        require(m is not None,"Unknown DFU listing")
        entries.append(m.groups())
    ids={(vid.lower(),dev,s) for vid,dev,alt,name,s in entries}
    require(len(ids)==1,"Exactly one ROM DFU target is required")
    vid,dev,serial=next(iter(ids))
    require(vid=="0483:df11" and dev==port and re.fullmatch(r"[A-Za-z0-9_-]{1,80}",serial),"DFU identity or port changed")
    maps=[name for _,_,alt,name,_ in entries if alt=="0"]
    require(len(maps)==1,"Expected one internal application flash map")
    m=re.fullmatch(r"@Internal Flash\s*/0x08000000/\s*(.+)",maps[0],re.I)
    require(m is not None,"Unknown flash map")
    base=0x08000000;end=base;boundaries={base}
    for desc in m.group(1).split(","):
        x=re.fullmatch(r"\s*(\d+)\s*\*\s*(\d+)\s*([BKM])([a-g])\s*",desc,re.I)
        require(x is not None and x[4].lower()=="g","Unexpected non-R/W/erase flash segment")
        n=int(x[1]);size=int(x[2])*{"B":1,"K":1024,"M":1024**2}[x[3].upper()]
        require(0<n<=2048 and 0<size<=1024**2,"Invalid flash sector")
        for _ in range(n):
            end+=size;boundaries.add(end)
        require(end-base<=max(p["dfu_sizes_kib"])*1024,"DFU map exceeds selected MCU")
    require((end-base) in [k*1024 for k in p["dfu_sizes_kib"]],f"Unexpected flash capacity {(end-base)//1024} KiB")
    address=p["address"]
    require(address in boundaries and address+image_size<=end,"Application not aligned or does not fit physical flash")
    return serial

def wait_dfu(board,port,size):
    return transport.wait_dfu(board,port,lambda text,b,p:dfu_map(text,b,p,size))

def scan(board,port,size):
    r=subprocess.run([transport.DFU,"-l"],check=True,capture_output=True,text=True,timeout=10)
    return dfu_map(r.stdout+"\n"+r.stderr,board,port,size)

def wait_runtime(board,port):
    until=time.monotonic()+20
    while time.monotonic()<until:
        try: current=runtime_identity(board)
        except (OSError,ValueError): time.sleep(.25);continue
        require(current[1]==port,"Board returned on different USB port")
        return current
    raise RuntimeError("Board did not return to native USB; verify physically before retrying")
