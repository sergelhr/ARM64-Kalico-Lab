"""Invalid inputs only: verify broker and tRPC validation without hardware I/O."""
import json
import socket
import sys
import urllib.request
import urllib.error

url=sys.argv[1]
for route,body in [
    ("candidateIdentify",{"board":"ldo-orbitool-o2s-t0","confirmed":False}),
    ("candidateIdentify",{"board":"unknown-board","confirmed":True}),
    ("candidateFlash",{"board":"ldo-orbitool-o2s-t0","sha256":"0"*64,"confirmed":False}),
]:
    req=urllib.request.Request(url+"/api/trpc/mcu."+route,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    try:
        urllib.request.urlopen(req,timeout=10)
        raise RuntimeError("Unexpected success for invalid request")
    except urllib.error.HTTPError as e:
        assert e.code==400,(route,e.code,e.read())
# No serial access: malformed/unconfirmed operation must fail before any board check.
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
    s.settimeout(15)
    s.connect("/run/ratos-kalico-flash/o2s.sock")
    s.sendall(b'{"action":"identify","board":"ldo-orbitool-o2s-t0","confirmed":false}\n')
    response=json.loads(s.makefile("rb").readline(4096))
    assert response["ok"] is False and "explicitly confirmed" in response["message"],response
print("Direct USB MCU broker and mutation guards verified; no hardware used.")
