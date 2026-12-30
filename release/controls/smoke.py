#!/usr/bin/env python3
"""Exercise real save and denied legacy routes without touching live config/MCUs."""
import json
from pathlib import Path
import shutil
import stat
import sys
import urllib.error
import urllib.request

URL=sys.argv[1]
BASE=Path("/var/lib/ratos-kalico-preview/data/saved-configurations")


def post(route,data):
    r=urllib.request.Request(URL+"/api/trpc/"+route,data=json.dumps(data).encode(),headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(r,timeout=90) as response:
            return response.status,json.load(response)
    except urllib.error.HTTPError as e:
        return e.code,json.loads(e.read())


def main():
    config=json.loads((Path(__file__).parent/"smoke-fixture.json").read_text())
    code,response=post("printer.exportReviewBundle",{"config":config,"persist":True})
    assert code==200,(code,response)
    bundle=response["result"]["data"]
    saved=Path(bundle["saved_path"])
    assert saved.parent==BASE and saved.name and not saved.is_symlink() and saved.is_dir()
    try:
        assert bundle["operational"] is False and bundle["printer_config_activated"] is False
        files={f["fileName"]:f["content"] for f in bundle["files"]}
        assert {"printer.cfg","RatOS.cfg"}<=files.keys()
        for name,content in files.items():
            assert "/" not in name
            assert (saved/name).read_text()==content
        assert json.loads((saved/"review.json").read_text())["configuration"]==bundle["configuration"]
        assert stat.S_IMODE(saved.stat().st_mode)==0o700
    finally:
        shutil.rmtree(saved)
    for route,data,expected in [
        ("printer.saveConfiguration",{},403),("mcu.compile",{},403),
        ("mcu.flashViaPath",{},403),("mcu.dfuFlash",{},403),
        ("mcu.candidateCompile",{"board":"unknown"},400),
        ("mcu.candidateFlash",{"board":"btt-manta-m8p-20","sha256":"0"*64,"confirmed":False},400),
    ]:
        code,_=post(route,data)
        assert code==expected,(route,code)
    print("Persistent candidate save and restricted firmware routes verified; no actual compile/flash in smoke test.")


if __name__=="__main__":main()
