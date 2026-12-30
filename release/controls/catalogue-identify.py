#!/usr/bin/env python3
"""Identify only the exact selected native MCU as pi, using the existing native helper."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import catalogue_usb as usb
from catalogue import profile, PIN, require
sys.path.insert(0,"/usr/local/lib/ratos-kalico")
from firmware_identify import identify, classify

def main(board):
    report=dict(board=board,host_commit=PIN,checked_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                status="unavailable",protocol_compatible=None)
    try:
        require(os.getuid()!=0,"Run identity as pi")
        require(subprocess.check_output(["git","-C","/home/pi/klipper","rev-parse","HEAD"],text=True).strip()==PIN,"Kalico source mismatch")
        p=profile(board);before=usb.runtime_identity(board)
        report.update(expected_mcu=p["mcu"],alias_present=(Path("/dev/RatOS")/board).is_symlink())
        report.update(identify(before[0]))
        require(usb.runtime_identity(board)==before,"USB identity changed during check")
        report.update(classify(report["version"],report["app"],report["mcu"],p["mcu"]))
        report["status"]="identified" if report["mcu_matches"] else "mcu-mismatch"
    except Exception as exc:
        report.update(status="unavailable",error=str(exc)[:300])
    print(json.dumps(report))
    return 0 if report["status"]=="identified" else 1

if __name__=="__main__":
    if len(sys.argv)!=2: raise SystemExit("Expected board ID")
    sys.exit(main(sys.argv[1]))
