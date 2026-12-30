#!/usr/bin/env python3
"""Check exact export endpoint and denied live-save/firmware mutations."""
import json
from pathlib import Path
import sys
import urllib.request
import urllib.error

from audit_candidate import validate_bundle


def post(procedure, data):
    req = urllib.request.Request("http://127.0.0.1:3000/configure/api/trpc/" + procedure,
                                 data=json.dumps(data).encode(), headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def smoke(path):
    fixture = json.loads(Path(path).read_text())
    for size in (400, "400", {"x": 400, "y": 400, "z": 400}):
        body = {"config": dict(fixture, size=size)}
        code, response = post("printer.exportReviewBundle", body)
        assert code == 200, (code, response)
        d = response["result"]["data"]
        files = validate_bundle(d)
        assert d["configuration"]["printer"] == fixture["printer"]
        assert d["configuration"]["size"] == size
        assert d["configuration"]["toolheads"][0]["toolboard"] == fixture["toolheads"][0]["toolboard"]
        assert "[include RatOS.cfg]" in files["printer.cfg"]
        assert "[include RatOS/printers/v-core-3-hybrid/400.cfg]" in files["RatOS.cfg"]
        assert "rref: 12000" in files["RatOS.cfg"]
    code, response = post("printer.exportReviewBundle", {"config": dict(fixture, size={"x": 400, "y": 400, "z": 399})})
    assert code >= 400, (code, response)
    body = {"config": fixture}
    for procedure in ("printer.saveConfiguration", "printer.flashBeacon", "printer.regenerateConfiguration"):
        code, result = post(procedure, body)
        # Some unsupported procedure names do not exist; verify save/flash specifically.
        assert code == 403 or (procedure == "printer.regenerateConfiguration" and code == 404), (procedure, code, result)
    print("Numeric, string, actual wizard size-object exports and blocked save/flash checks passed")


if __name__ == "__main__":
    smoke(sys.argv[1])
