#!/usr/bin/env python3
"""Check exact Kconfig identity and candidate file hashes. No device I/O."""
import hashlib
import json
from pathlib import Path
import re
import sys

PIN = "d13618c659f49b1a9235c80a5b16fc4cc6967952"
BOARDS = {
    "btt-manta-m8p-20": ("stm32h723xx", "CONFIG_MACH_STM32H723", 0x08020000, 25_000_000, 512*1024),
    "ldo-orbitool-o2s-t0": ("stm32f072xb", "CONFIG_MACH_STM32F072", 0x08000000, 12_000_000, 128*1024),
}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def config(board, file):
    mcu, select, address, clock, capacity = BOARDS[board]
    vals = {}
    for line in Path(file).read_text().splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            k,v=line.split("=",1)
            require(k not in vals, "Duplicate Kconfig symbol")
            vals[k]=v.strip().strip('"')
    require(vals[select]=="y" and vals["CONFIG_MCU"]==mcu, "Wrong MCU")
    require(vals["CONFIG_USB"]==vals["CONFIG_USBSERIAL"]=="y" and vals["CONFIG_USB_SERIAL_NUMBER"]==board, "Wrong USB identity")
    require(int(vals["CONFIG_FLASH_APPLICATION_ADDRESS"],0)==address and int(vals["CONFIG_CLOCK_REF_FREQ"],0)==clock, "Wrong address/clock")
    require(vals.get("CONFIG_INITIAL_PINS","")=="" and vals.get("CONFIG_USB_SERIAL_NUMBER_CHIPID")!="y", "Unexpected startup pins/serial")
    require(vals.get("CONFIG_CANBUS")!="y" and vals.get("CONFIG_USBCANBUS")!="y", "CAN not supported")
    return mcu,address,capacity


def describe(board, directory):
    mcu,address,capacity=config(board,directory/"firmware.config")
    blob=(directory/"klipper.bin").read_bytes()
    require(1024<=len(blob)<=capacity-(address-0x08000000), "Invalid binary length")
    d=json.loads((directory/"klipper.dict").read_text())
    version=d["version"]
    match=re.search(r"(?:^|-)g?([0-9a-f]{7,40})$",version)
    require(d["config"]["MCU"]==mcu and match and PIN.startswith(match.group(1)), "Wrong dictionary MCU/source")
    require(d.get("commands") and d.get("responses"), "Missing dictionary")
    return dict(board=board, host_commit=PIN, firmware_version=version, address=hex(address),
                bytes=len(blob),sha256=hashlib.sha256(blob).hexdigest(),
                initial_pins="",hardware_tested=False,flash_authorized=False)


if __name__=="__main__":
    action,board,name=sys.argv[1:]
    if action=="config":
        config(board,name)
    else:
        directory=Path(name)
        result=describe(board,directory)
        if action=="report":
            (directory/"candidate.json").write_text(json.dumps(result,indent=2)+"\n")
        elif action=="verify":
            require(json.loads((directory/"candidate.json").read_text())==result,"Candidate metadata changed")
        else:
            raise ValueError("Unknown action")
