#!/usr/bin/env python3
"""Compile one pinned RatOS catalogue profile as pi. Never invokes a flash target."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from catalogue import (ROOT,PIN,RATOS_PIN,LEGACY,profile,get_source,prepare,validate_config,describe,require)

def run(*args,**kw):
    return subprocess.run(args,check=True,**kw)

def main(board):
    p=profile(board)
    require(os.getuid()!=0 and os.environ.get("HOME")=="/home/pi","Compile as pi")
    # Keep the byte-identical previously validated toolchains and cached
    # candidates for Manta/O2s T0. The remaining profiles use the catalogue path.
    if board in LEGACY:
        run(str(Path(__file__).parent/"compile-firmware.sh"),board)
        return
    repo=Path("/home/pi/klipper");ratos=Path("/home/pi/ratos-configurator")
    for path,pin in ((repo,PIN),(ratos,RATOS_PIN)):
        require(subprocess.check_output(["git","-C",str(path),"rev-parse","HEAD"],text=True).strip()==pin,"Pinned source mismatch")
    tools=["git","make","gcc"]
    if p["mcu"]=="atmega2560": tools+=["avr-gcc","avr-objcopy"]
    elif not p["host"]: tools+=["arm-none-eabi-gcc","arm-none-eabi-objcopy"]
    if p["binary"].endswith(".uf2"): tools+=["g++"]
    for tool in tools:
        require(shutil.which(tool),f"Missing compiler tool: {tool}")
    os.umask(0o077); ROOT.mkdir(parents=True,exist_ok=True)
    require(not ROOT.is_symlink() and ROOT.is_dir(),"Unsafe firmware cache")
    with (ROOT/".compile.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        dest=ROOT/board
        if dest.exists():
            require(dest.is_dir() and not dest.is_symlink(),"Unsafe cached firmware")
            require(json.loads((dest/"candidate.json").read_text())==describe(board,dest),"Candidate cache validation failed")
            print("Candidate already compiled",dest);return
        require(not dest.is_symlink(),"Unsafe destination")
        log=ROOT/(board+"-compile.log")
        with tempfile.TemporaryDirectory(prefix=".build-",dir=ROOT) as td:
            work=Path(td);source=work/"kalico";result=work/"result"
            try:
                with log.open("w") as out:
                    run("git","clone","--quiet","--local","--no-hardlinks","--no-checkout",str(repo),str(source),stdout=out,stderr=out)
                    run("git","-C",str(source),"checkout","--quiet","--detach",PIN,stdout=out,stderr=out)
                    config=source/".config";config.write_bytes(prepare(board,get_source(ratos,board)))
                    run("make","olddefconfig",cwd=source,stdout=out,stderr=out)
                    validate_config(board,config.read_bytes())
                    run("make","clean",cwd=source,stdout=out,stderr=out)
                    run("make","-j2",cwd=source,stdout=out,stderr=out)
                    result.mkdir()
                    for orig,name in ((config,"firmware.config"),(source/"out/klipper.dict","klipper.dict"),(source/"out"/p["binary"],p["binary"])):
                        shutil.copyfile(orig,result/name)
                    (result/"candidate.json").write_text(json.dumps(describe(board,result),indent=2)+"\n")
                    result.rename(dest)
            except Exception:
                print(f"Compilation failed: {log}",file=sys.stderr)
                if log.exists(): print("\n".join(log.read_text(errors="replace").splitlines()[-40:]),file=sys.stderr)
                raise
    print("Candidate compiled",dest)

if __name__=="__main__":
    os.environ["PATH"]="/usr/bin:/bin"
    if len(sys.argv)!=2: raise SystemExit("Expected board ID")
    main(sys.argv[1])
