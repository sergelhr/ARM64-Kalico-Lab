"""Pinned board profiles and Kconfig validation shared by compiler and broker."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

HERE=Path(__file__).resolve().parent
DATA=json.loads((HERE/"firmware-catalogue.json").read_text())
RATOS_PIN=DATA["ratos_commit"]
PIN=DATA["kalico_commit"]
PROFILES=DATA["profiles"]
ROOT=Path("/var/lib/ratos-kalico-preview/data/firmware")
LEGACY=frozenset(("btt-manta-m8p-20","ldo-orbitool-o2s-t0"))

def require(ok,msg):
    if not ok: raise ValueError(msg)

def profile(board):
    require(isinstance(board,str) and board in PROFILES,"Unknown catalogue board")
    return PROFILES[board]

def kv(raw):
    vals={}
    for line in raw.decode().splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            k,v=line.split("=",1)
            require(k not in vals,"Duplicate Kconfig symbol")
            vals[k]=v.strip().strip('"')
    return vals

def get_source(repo,board):
    p=profile(board)
    raw=subprocess.check_output(["git","-C",str(repo),"show",
        f"{RATOS_PIN}:configuration/boards/{p['base']}/firmware.config"])
    require(hashlib.sha256(raw).hexdigest()==p["config_sha256"],"Pinned firmware configuration hash changed")
    return raw

def prepare(board,raw):
    p=profile(board)
    require(hashlib.sha256(raw).hexdigest()==p["config_sha256"],"Pinned firmware configuration hash changed")
    s=raw.decode()
    if p["native_usb"]:
        s,n=re.subn(r'^CONFIG_USB_SERIAL_NUMBER="[^"]*"\s*$',f'CONFIG_USB_SERIAL_NUMBER="{board}"',s,flags=re.M)
        require(n==1,"Expected one USB serial setting")
    if board=="btt-manta-m8p-20":
        s,n=re.subn(r'^CONFIG_INITIAL_PINS="PD14"\s*$', 'CONFIG_INITIAL_PINS=""',s,flags=re.M)
        require(n==1,"Unexpected Manta startup pin configuration")
    if p["mcu"]=="rp2040":
        # Rename old RP2040 choice/transport symbols to Kalico's RPXXXX.
        if not re.search(r'^CONFIG_MACH_RPXXXX=y\s*$',s,re.M):
            s=re.sub(r'^CONFIG_MACH_RP2040=y\s*$', 'CONFIG_MACH_RPXXXX=y\nCONFIG_MACH_RP2040=y',s,flags=re.M)
        s=re.sub(r'CONFIG_RP2040_(SELECT|FLASH_START_[0-9A-F]+|USB|USBCANBUS|CANBUS(?:_GPIO_[RT]X)?)\b',
                 r'CONFIG_RPXXXX_\1',s)
    return (s.rstrip()+"\n").encode()

def validate_config(board,raw):
    p=profile(board);v=kv(raw)
    require(v.get(p["select"])=="y","Wrong MCU selection after olddefconfig")
    if not p["host"]:
        require(v.get("CONFIG_MCU")==p["mcu"],"Wrong derived MCU")
    if p["address"] is not None:
        require(int(v.get("CONFIG_FLASH_APPLICATION_ADDRESS",v.get("CONFIG_FLASH_START","-1")),0)==p["address"],"Wrong application address")
    if p["clock_ref"] is not None:
        require(int(v.get("CONFIG_CLOCK_REF_FREQ","-1"))==p["clock_ref"],"Wrong reference clock")
    require(v.get("CONFIG_INITIAL_PINS","")==p["initial_pins"],"Unexpected initial pin configuration")
    require(v.get("CONFIG_CANBUS")!="y" and v.get("CONFIG_USBCANBUS")!="y" and v.get("CONFIG_CANSERIAL")!="y","CAN not selected in this catalogue")
    if p["native_usb"]:
        require(v.get("CONFIG_USB")==v.get("CONFIG_USBSERIAL")=="y" and
                v.get("CONFIG_USB_SERIAL_NUMBER")==board and v.get("CONFIG_USB_SERIAL_NUMBER_CHIPID")!="y",
                "Wrong native USB identity")
        require(int(v["CONFIG_USB_VENDOR_ID"],0)==int(p["vid"],16) and int(v["CONFIG_USB_DEVICE_ID"],0)==int(p["pid"],16),
                "Wrong USB VID/PID")
    elif not p["host"]:
        require(v.get("CONFIG_SERIAL")=="y" and v.get("CONFIG_USBSERIAL")!="y","Wrong serial interface")
    return v

def validate_dictionary(board,raw):
    p=profile(board);d=json.loads(raw)
    ver=d["version"];match=re.search(r"-g([a-f0-9]{7,40})$",ver)
    require(d["config"]["MCU"]==p["mcu"] and match and PIN.startswith(match[1]),"Wrong binary dictionary MCU/source")
    require(d["config"].get("INITIAL_PINS","")==p["initial_pins"],"Wrong dictionary startup pins")
    require(d.get("commands") and d.get("responses"),"Incomplete dictionary")
    return d

def validate_artifact(board,blob):
    p=profile(board)
    require(1024<=len(blob)<=8*1024*1024,"Unexpected firmware artifact size")
    if p["binary"].endswith(".uf2"):
        require(len(blob)%512==0,"Invalid UF2 size")
        targets=set()
        for i in range(0,len(blob),512):
            a,b,flags,address,size,num,total,family=struct.unpack_from("<8I",blob,i)
            require(a==0x0A324655 and b==0x9E5D5157 and struct.unpack_from("<I",blob,i+508)[0]==0x0AB16F30,
                    "Invalid UF2 block")
            require(flags&0x2000 and family==0xe48bff56 and size==256 and total==len(blob)//512 and num==i//512,
                    "Unexpected RP2040 UF2 block")
            require(address%256==0 and 0x10000000<=address<0x10200000 and address not in targets,"UF2 outside application flash")
            targets.add(address)
        require(min(targets)==0x10000000,"UF2 lacks RP2040 stage2")
    elif p["binary"].endswith(".elf.hex"):
        # Intel HEX format; no write to programmer or device here.
        require(blob.startswith(b":") and b":00000001FF" in blob.upper(),"Expected Intel HEX")
    elif p["binary"].endswith(".elf"):
        require(blob[:4]==b"\x7fELF","Expected native ELF")
    elif p["mcu"].startswith("stm32"):
        require(len(blob)<=min(p["dfu_sizes_kib"])*1024-(p["address"]-0x08000000),"Image exceeds conservative MCU application capacity")
    return hashlib.sha256(blob).hexdigest()

def describe(board,directory):
    p=profile(board)
    validate_config(board,(directory/"firmware.config").read_bytes())
    d=validate_dictionary(board,(directory/"klipper.dict").read_bytes())
    artifact=(directory/p["binary"]).read_bytes()
    return dict(board=board,host_commit=PIN,firmware_version=d["version"],
        address=hex(p["address"]) if p["address"] is not None else "not applicable",
        artifact=p["binary"],download=p["download"],bytes=len(artifact),sha256=validate_artifact(board,artifact),
        dictionary_sha256=hashlib.sha256((directory/"klipper.dict").read_bytes()).hexdigest(),
        initial_pins=p["initial_pins"],method=p["method"],hardware_tested=False,flash_authorized=False)
