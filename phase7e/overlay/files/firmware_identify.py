#!/usr/bin/env python3
"""Identify only the two observed USB MCUs using pinned Kalico's identify exchange.
No reset(), flash, configuration, programmer-leave sequence or motion commands.
Opening USB serial can still affect a board; use only with power outputs isolated.
"""
import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from types import SimpleNamespace

HOST_COMMIT="d13618c659f49b1a9235c80a5b16fc4cc6967952"
BOARDS={
    "btt-manta-m8p-20": ("stm32h723xx","usb-Klipper_stm32h723xx_btt-manta-m8p-20-if00"),
    "ldo-orbitool-o2s-t0": ("stm32f072xb","usb-Klipper_stm32f072xb_ldo-orbitool-o2s-t0-if00"),
}
ROOT=Path("/home/pi/klipper")

def identity(board, pathroot=Path("/dev")):
    expected, serial_id=BOARDS[board]
    byid=pathroot/"serial/by-id"/serial_id
    target=byid.resolve(strict=True)
    if not byid.is_symlink() or target.parent!=pathroot or not re.fullmatch(r"ttyACM\d+",target.name) or not stat.S_ISCHR(target.stat().st_mode):
        raise ValueError("Expected known USB ACM character device")
    alias=pathroot/"RatOS"/board
    alias_ok=alias.is_symlink() and alias.resolve()==target
    if (alias.exists() or alias.is_symlink()) and not alias_ok:
        raise ValueError("Conflicting RatOS alias")
    return expected, byid, target, alias_ok

def classify(version, app, mcu, expected):
    match=re.search(r"(?:^|-)g?([0-9a-f]{7,40})$",version)
    same_commit=bool(match and HOST_COMMIT.startswith(match.group(1)))
    return {"mcu_matches":mcu==expected,
            "source_commit_matches":same_commit,
            "app_is_kalico":app.casefold()=="kalico",
            "protocol_compatible":None}

def identify(port):
    # The pinned connect_uart() sends an AVR programmer leave sequence.
    # Use the pinned serial reader's identify-only session with an exclusive port.
    sys.path.insert(0,str(ROOT))
    from klippy import compat
    compat.install()
    from klippy import reactor, serialhdl, util
    from klippy.extras import danger_options
    import serial
    danger_options.DANGER_OPTIONS=SimpleNamespace(log_serial_reader_warnings=False)
    clock=reactor.Reactor()
    reader=serialhdl.SerialReader(clock)
    result={}
    def work(eventtime):
        device=None
        try:
            device=serial.Serial(port=None,baudrate=250000,timeout=0,exclusive=True)
            device.dtr=False
            device.rts=False
            device.port=str(port)
            device.open()
            util.clear_hupcl(device.fileno())
            if not reader._start_session(device):
                raise RuntimeError("No complete identify response")
            parser=reader.get_msgparser()
            version, build=parser.get_version_info()
            app=parser.get_app_info()
            mcu=parser.get_constant("MCU","")
            raw=parser.get_raw_data_dictionary()
            if not isinstance(raw,bytes) or not version or not mcu:
                raise RuntimeError("Incomplete MCU dictionary")
            result.update(version=version,build=build,app=app,mcu=mcu,dictionary_sha256=hashlib.sha256(raw).hexdigest())
        except Exception as exc:
            result["error"]=str(exc)[:300]
        finally:
            try:
                reader.disconnect()
                if device is not None and device.is_open:
                    device.close()
            finally:
                clock.end()
    clock.register_callback(work)
    try: clock.run()
    finally: clock.finalize()
    if "error" in result: raise RuntimeError(result["error"])
    return result

def main():
    if len(sys.argv)!=2 or sys.argv[1] not in BOARDS:
        raise SystemExit("Expected one known board ID")
    if os.getuid()==0:
        raise SystemExit("Run identify as the pi user only")
    board=sys.argv[1]
    result={"board":board,"host_commit":HOST_COMMIT,"checked_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "status":"unavailable","protocol_compatible":None}
    try:
        actual=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
        if actual!=HOST_COMMIT: raise RuntimeError("Unqualified Kalico source commit")
        expected, byid, target, alias_ok=identity(board)
        result.update(expected_mcu=expected,alias_present=alias_ok)
        result.update(identify(byid))
        _,_,after,alias_after=identity(board)
        if target!=after or alias_after!=alias_ok: raise RuntimeError("USB identity changed during check")
        result.update(classify(result["version"],result["app"],result["mcu"],expected))
        result["status"]="identified" if result["mcu_matches"] else "mcu-mismatch"
    except Exception as exc:
        # Never retain an earlier successful result after this failed attempt.
        result={"board":board,"host_commit":HOST_COMMIT,"checked_at":result["checked_at"],
                "status":"unavailable","error":str(exc)[:300],"protocol_compatible":None}
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result["status"]=="identified" else 1

if __name__=="__main__":
    logging.basicConfig(level=logging.WARNING,stream=sys.stderr)
    sys.exit(main())
