"""Only firmware queries via HTTP, no serial/device I/O."""
import json
import sys
import urllib.parse
import urllib.request
for board in ("btt-manta-m8p-20","ldo-orbitool-o2s-t0"):
    url=sys.argv[1]+"/api/trpc/mcu.installedFirmware?"+urllib.parse.urlencode({"input":json.dumps({"board":board})})
    with urllib.request.urlopen(url,timeout=15) as r:
        d=json.load(r)["result"]["data"]
    assert d["board"]==board and d["source"] in ("connected","last-identified","unavailable"),d
    assert (d["version"] is None)==(d["source"]=="unavailable"),d
print("Installed firmware query passed for both supported boards.")
