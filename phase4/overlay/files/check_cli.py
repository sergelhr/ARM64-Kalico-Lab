#!/usr/bin/env python3
"""Check the real RatOS postprocessor protocol consumed by the Klippy extra."""
import json
import sys
from pathlib import Path

def check(path):
    records = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    assert records, "No NDJSON records"
    assert not any(row["result"] in ("error", "warning") for row in records), records
    success = [row for row in records if row["result"] == "success"]
    assert len(success) == 1, records
    payload = success[0]["payload"]
    assert payload["printability"] == "READY", payload
    assert payload["generatorVersion"].startswith("2.8.0")
    assert payload["isProcessed"] is False
    print("Non-IDEX CLI inspection protocol passed (file only; no transform)")
if __name__ == "__main__":
    check(sys.argv[1])
