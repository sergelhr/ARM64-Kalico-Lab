#!/usr/bin/env python3
"""Generate the firmware catalogue from a pinned RatOS checkout; no device I/O."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

RATOS_PIN = "9a820c035a4f112a5c78087ab343b5523be62831"
KALICO_PIN = "d13618c659f49b1a9235c80a5b16fc4cc6967952"
# Documented STM32 family options, checked again against the actual ROM DFU map.
# Physical capacities are not the conservative linked CONFIG_FLASH_SIZE.
CAPS_KIB = {
    "stm32f042x6": [32], "stm32f072xb": [128],
    "stm32g0b1xx": [128, 256, 512], "stm32h723xx": [512, 1024],
    "stm32h743xx": [1024, 2048], "stm32f446xx": [256, 512],
    "stm32f407xx": [512, 1024], "stm32f429xx": [512, 1024, 2048],
}
SELECT = {s: "CONFIG_MACH_" + s.upper().removesuffix("XX") for s in CAPS_KIB}
SELECT.update(stm32f042x6="CONFIG_MACH_STM32F042", stm32f072xb="CONFIG_MACH_STM32F072",
              rp2040="CONFIG_MACH_RP2040", lpc1768="CONFIG_MACH_LPC1768",
              lpc1769="CONFIG_MACH_LPC1769", atmega2560="CONFIG_MACH_atmega2560",
              linux="CONFIG_MACH_LINUX")

def kv(raw):
    pairs={}
    for line in raw.decode().splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            k,v=line.split("=",1)
            if k in pairs: raise ValueError(f"duplicate symbol {k}")
            pairs[k]=v.strip().strip('"')
    return pairs

def digest(raw): return hashlib.sha256(raw).hexdigest()

def build(sources):
    profiles={}
    for base,(definition,raw) in sorted(sources.items()):
        j=json.loads(definition)
        board_id=j["id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]+",base) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]+",board_id):
            raise ValueError("Invalid catalogue board ID")
        v=kv(raw)
        host=j.get("isHost") is True
        tool=j.get("isToolboard") is True
        mcu="linux" if host else v["CONFIG_MCU"]
        # Upstream O2s derived MCU is stale; processor choice and observed board
        # are F072. olddefconfig recalculates the derived constants.
        if base=="ldo-orbitool-o2s":
            if v.get("CONFIG_MACH_STM32F072")!="y": raise ValueError("O2s processor selection changed")
            mcu="stm32f072xb"
        select=SELECT[mcu]
        if v.get(select)!="y": raise ValueError(f"Unexpected processor choice: {base}")
        address=v.get("CONFIG_FLASH_APPLICATION_ADDRESS",v.get("CONFIG_FLASH_START"))
        address=int(address,0) if address else None
        clock=v.get("CONFIG_CLOCK_REF_FREQ")
        clock=int(clock) if clock else None
        native=v.get("CONFIG_USBSERIAL")=="y" and not host
        initial=v.get("CONFIG_INITIAL_PINS","")
        if base=="btt-manta-m8p-20": initial="" # user-specific relay-free override
        automatic=j.get("flashScript") is not None and j.get("disableAutoFlash") is not True
        output=j["firmwareBinaryName"]
        suffix=".elf.hex" if output.endswith(".elf.hex") else Path(output).suffix
        if suffix not in (".bin",".uf2",".elf",".elf.hex"): raise ValueError(f"Unsupported firmware artifact {output}")
        if host: method="host-install"
        elif not native: method="avr-manual" if mcu.startswith("atmega") else "board-manual"
        elif mcu.startswith("lpc"): method="sd-card"
        elif mcu=="rp2040":
            # The Nitehawk uses 16 KiB Katapult, not ROM UF2. Keep the vendor
            # loader and the upstream app offset; no full-flash substitution.
            method="katapult-manual" if address==0x10004000 else "uf2-manual"
        elif base=="prusa-buddy" or not automatic or initial:
            method="board-manual" if base=="prusa-buddy" or initial else "dfu-manual"
        elif mcu in CAPS_KIB and address in (0x08000000,0x08002000,0x08008000,0x08020000):
            method="stm32-auto"
        else: method="board-manual"
        for number in ((0,1) if tool else (None,)):
            bid=board_id if number is None else f"{board_id}-t{number}"
            if bid in profiles: raise ValueError("Duplicate board ID")
            profiles[bid]={"base":base,"tool":number,"label":j["name"],"mcu":mcu,"select":select,
                "address":address,"clock_ref":clock,"native_usb":native,"initial_pins":initial,
                "vid":v.get("CONFIG_USB_VENDOR_ID","0x1d50").removeprefix("0x").lower(),
                "pid":v.get("CONFIG_USB_DEVICE_ID","0x614e").removeprefix("0x").lower(),
                "binary":"klipper"+suffix,"download":bid+"-kalico"+suffix,
                "upstream_binary":output,"method":method,"upstream_automatic":automatic,
                "dfu_sizes_kib":CAPS_KIB.get(mcu,[]),"config_sha256":digest(raw),
                "definition_sha256":digest(definition),
                "upstream_dfu":j.get("dfu"),"documentation":j.get("documentationLink"),
                "host":host,"serial_path":j.get("serialPath") if host else None,
                "hardware_tested":bid in ("ldo-orbitool-o2s-t0","btt-manta-m8p-20")}
    return {"ratos_commit":RATOS_PIN,"kalico_commit":KALICO_PIN,"profiles":profiles,
            "excluded":{"beacon":"Vendor Beacon firmware, not a Kalico MCU firmware target."}}

def checkout_sources(repo):
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args])
    names=git("ls-tree","--name-only",RATOS_PIN+":configuration/boards").decode().splitlines()
    result={}
    for name in names:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]+",name): continue
        if name == "beacon":
            # Vendor firmware: not a Kalico firmware compilation target.
            continue
        base=f"{RATOS_PIN}:configuration/boards/{name}/"
        try:
            d=git("show",base+"board-definition.json")
        except subprocess.CalledProcessError:
            if name=="beacon": continue
            raise
        result[name]=(d,git("show",base+"firmware.config"))
    return result

if __name__=="__main__":
    print(json.dumps(build(checkout_sources(Path(sys.argv[1]))),indent=2,sort_keys=True))
