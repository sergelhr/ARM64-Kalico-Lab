"""Only read status and send invalid requests; no serial, bootloader or compiler action."""
import json
import socket
import sys
import urllib.parse
import urllib.request
from urllib.error import HTTPError
from catalogue import PROFILES
URL=sys.argv[1]
for b in ("btt-octopus-11","btt-ebb42-12-t0","btt-ebb42-12-t1","btt-skr-14",
          "btt-sb-2209-10-rp-t0","ldo-nitehawk-36-t1","prusa-einsy","klipper_host_mcu"):
    assert b in PROFILES,b
    url=URL+"/api/trpc/mcu.installedFirmware?"+urllib.parse.urlencode({"input":json.dumps({"board":b})})
    with urllib.request.urlopen(url,timeout=15) as r: d=json.load(r)["result"]["data"]
    assert d["board"]==b and d["mcu"]==PROFILES[b]["mcu"],d
# Broker must reject manual profiles before opening any hardware or taking a lock.
for data in (
    {"action":"flash","board":"btt-ebb42-11-t0","confirmed":True,"sha256":"0"*64},
    {"action":"flash","board":"btt-skr-14","confirmed":True,"sha256":"0"*64},
    {"action":"flash","board":"ldo-nitehawk-36-t1","confirmed":True,"sha256":"0"*64},
    {"action":"identify","board":"prusa-einsy","confirmed":True},
    {"action":"identify","board":"btt-ebb42-12-t2","confirmed":True}
):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(15);s.connect("/run/ratos-kalico-flash/o2s.sock")
        s.sendall((json.dumps(data)+"\n").encode())
        d=json.loads(s.makefile("rb").readline(4096));assert d["ok"] is False,d
print("Catalogue family queries and manual/unknown board guards passed; no device accessed.")
