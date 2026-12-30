#!/usr/bin/env python3
"""Check resolved Kconfig and record candidate binaries; never flash."""
import hashlib
import json
from pathlib import Path
import re
import sys
PIN="d13618c659f49b1a9235c80a5b16fc4cc6967952"
BOARDS={
 "btt-manta-m8p-20":("stm32h723xx","CONFIG_MACH_STM32H723",0x8020000,25000000,"PD14"),
 "ldo-orbitool-o2s-t0":("stm32f072xb","CONFIG_MACH_STM32F072",0x8000000,12000000,""),
}
def cfg(path):
    d={}
    for line in Path(path).read_text().splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            k,v=line.split("=",1)
            if k in d: raise ValueError("Duplicate Kconfig symbol "+k)
            d[k]=v.strip().strip('"')
    return d

def check(board,path):
    mcu,select,address,clock,initial=BOARDS[board];c=cfg(path)
    assert c[select]=="y" and c["CONFIG_MCU"]==mcu
    assert c["CONFIG_USB"]=="y" and c["CONFIG_USBSERIAL"]=="y"
    assert c["CONFIG_USB_SERIAL_NUMBER"]==board
    assert int(c["CONFIG_FLASH_APPLICATION_ADDRESS"],0)==address
    assert int(c["CONFIG_CLOCK_REF_FREQ"],0)==clock
    assert c.get("CONFIG_INITIAL_PINS","")==initial
    assert c.get("CONFIG_USB_SERIAL_NUMBER_CHIPID")!="y"
    assert c.get("CONFIG_CANBUS")!="y" and c.get("CONFIG_USBCANBUS")!="y"
    return {"mcu":mcu,"flash_application_address":hex(address),"clock_ref_freq":clock,"usb_serial":board}

def report(board,root):
    meta=check(board,root/"firmware.config")
    d=json.loads((root/"klipper.dict").read_text())
    assert d["config"]["MCU"]==meta["mcu"]
    version=d["version"]
    match=re.search(r"(?:^|-)g?([0-9a-f]{7,40})$",version)
    assert match and PIN.startswith(match.group(1)), "Firmware source revision not established"
    assert d.get("commands") and d.get("responses"), "Missing firmware dictionary"
    files={}
    for name in ("firmware.config","klipper.bin","klipper.dict"):
        p=root/name
        assert p.is_file() and p.stat().st_size>0
        files[name]={"bytes":p.stat().st_size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
    meta.update(board=board,firmware_version=version,host_commit=PIN,files=files,
                compiled=True,flash_authorized=False,hardware_tested=False,protocol_compatible=None)
    (root/"candidate.json").write_text(json.dumps(meta,indent=2)+"\n")
    print(json.dumps(meta,indent=2))
if __name__=="__main__":
    if sys.argv[1]=="config": print(json.dumps(check(sys.argv[2],sys.argv[3])))
    elif sys.argv[1]=="report": report(sys.argv[2],Path(sys.argv[3]))
    else: raise SystemExit("Unknown action")
