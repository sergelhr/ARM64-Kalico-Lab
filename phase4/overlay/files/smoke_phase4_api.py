#!/usr/bin/env python3
"""Verify the built Configurator serves generated diffs and forbids saves."""
import urllib.request
import urllib.error
import json
import sys
import time
from pathlib import Path

url = "http://127.0.0.1:3039/configure"
def post(proc, payload):
    req = urllib.request.Request(url + "/api/trpc/" + proc, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())

def smoke(review):
    for attempt in range(60):
        try:
            with urllib.request.urlopen(url + "/wizard", timeout=5) as res:
                if res.status == 200:
                    break
        except (OSError, urllib.error.URLError):
            time.sleep(2)
    else:
        raise RuntimeError("Configurator did not start")
    for item in json.loads(Path(review).read_text())["results"]:
        code, response = post("printer.getFilesToWrite", {"config": item["fixture"]})
        if code != 200: raise RuntimeError(f"{item['label']}: HTTP {code}: {response}")
        files = response["result"]["data"]
        result = {f["fileName"]: f for f in files}
        assert result["printer.cfg"]["state"] == "created"
        assert "+[include RatOS.cfg]" in result["printer.cfg"]["diff"]
        size = item["fixture"]["size"]
        model = item["fixture"]["printer"]
        assert f"+[include RatOS/printers/{model}/{size}.cfg]" in result["RatOS.cfg"]["diff"]
        assert result["RatOS.cfg"]["state"] == "created"
        code, response = post("printer.saveConfiguration", {"config": item["fixture"]})
        assert code == 403, (code, response)
        print(f"{item['label']}: actual HTTP diff and forbidden save passed")
    code, response = post("printer.flashBeacon", {})
    assert code == 403, (code, response)
    print("Firmware flash remained forbidden")
if __name__ == "__main__":
    smoke(sys.argv[1])
