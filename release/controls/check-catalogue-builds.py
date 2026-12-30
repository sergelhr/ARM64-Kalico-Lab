#!/usr/bin/env python3
"""Optional Pi compile matrix after catalogue installation; no device operations."""
import argparse
import datetime
import json
from pathlib import Path
import subprocess
from catalogue import PROFILES

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all",action="store_true",help="All 66 profiles; repeated T0/T1 builds take disk space and time")
    parser.add_argument("boards",nargs="*",help="Exact catalogue IDs to compile")
    args=parser.parse_args()
    if args.all and args.boards: parser.error("Choose --all or explicit profiles")
    boards=list(PROFILES) if args.all else (args.boards or [
        "btt-manta-m8p-20","ldo-orbitool-o2s-t0","btt-octopus-11","btt-ebb42-12-t1",
        "btt-skr-14","btt-sb-2209-10-rp-t0","ldo-nitehawk-36-t1","prusa-einsy","klipper_host_mcu"])
    if any(b not in PROFILES for b in boards): parser.error("Unknown catalogue profile")
    report={"hardware_tested":False,"flashed":False,"results":[]}
    helper=Path("/usr/local/share/ratos-kalico-controls/catalogue-compile.py")
    for board in boards:
        print(f"Compiling {board}",flush=True)
        r=subprocess.run([str(helper),board])
        report["results"].append({"board":board,"exit":r.returncode,"compiled":r.returncode==0})
    path=Path.home()/("ratos-catalogue-build-"+datetime.datetime.now().strftime("%Y%m%d-%H%M%S")+".json")
    path.write_text(json.dumps(report,indent=2)+"\n")
    print("Compile-only results:",path)
    return 0 if all(r["compiled"] for r in report["results"]) else 1

if __name__=="__main__": raise SystemExit(main())
