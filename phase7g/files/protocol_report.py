#!/usr/bin/env python3
"""Root-side report validation. No hardware or service access."""
import datetime
import json
import math
from pathlib import Path
import sys

PIN = "d13618c659f49b1a9235c80a5b16fc4cc6967952"
SCOPE = "identify-get_config-clocksync-only"
BOARDS = {
    "btt-manta-m8p-20": ("stm32h723xx", "86d8decabf66011051b9c343ca9db5ff88c765b9012556536789fc3a8113aeb6"),
    "ldo-orbitool-o2s-t0": ("stm32f072xb", "9d9e3f93f453357d379e06b8d6b825864b87dc1f980e23896c12f82b509e3f44"),
}


def require(ok):
    if not ok:
        raise ValueError("Invalid protocol report")


def timestamp(d):
    dt = datetime.datetime.fromisoformat(d["checked_at"])
    require(dt.tzinfo is not None)


def bounded_number(x, lo, hi):
    return type(x) in (float, int) and math.isfinite(x) and lo <= x <= hi


def valid_config(d):
    return (isinstance(d, dict) and set(d) == {"is_config", "crc", "is_shutdown", "move_count"}
            and all(type(v) is int and v >= 0 for v in d.values()))


def passed(d):
    try:
        timestamp(d)
        if d["board"] == "beacon-revh":
            return (d["status"] == "usb-identified" and d["scope"] == "USB-enumeration-only"
                    and d["protocol_compatible"] is None and d["firmware_version"] is None
                    and isinstance(d["usb"], dict)
                    and bool(d["usb"].get("idVendor")) and bool(d["usb"].get("idProduct")))
        mcu, sha = BOARDS[d["board"]]
        flags = ("bench_protocol_compatible", "alias_present", "mcu_matches",
                 "source_commit_matches", "app_is_kalico", "dictionary_matches")
        config = d["config_before"]
        return (d["host_commit"] == PIN and d["protocol_scope"] == SCOPE
                and d["protocol_compatible"] is None and d["status"] == "identified"
                and d["mcu"] == d["expected_mcu"] == mcu and d["app"] == "Kalico"
                and d["version"] == "v2026.12.00-1-gd13618c6"
                and d["dictionary_sha256"] == d["expected_dictionary_sha256"] == sha
                and all(d[k] is True for k in flags)
                and valid_config(config) and config == d["config_after"]
                and config["is_config"] == config["is_shutdown"] == 0
                and bounded_number(d["clock_hz"], 1, 1_000_000_000)
                and bounded_number(d["estimated_clock_hz"], 1, 1_000_000_000)
                and abs(d["estimated_clock_hz"] / d["clock_hz"] - 1) <= 0.010001
                and bounded_number(d["clock_error_pct"], 0, 1)
                and type(d["clock_progress_windows"]) is int and 4 <= d["clock_progress_windows"] <= 5
                and bounded_number(d["observation_seconds"], 5, 50)
                and "error" not in d)
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def normalize(d, board, rc):
    require(isinstance(d, dict) and d["board"] == board)
    timestamp(d)
    require(d["protocol_compatible"] is None)
    if board == "beacon-revh":
        require(d["scope"] == "USB-enumeration-only" and d["firmware_version"] is None)
        require(d["status"] in ("usb-identified", "unavailable"))
        if "usb" in d:
            require(isinstance(d["usb"], dict) and all(
                k in ("idVendor", "idProduct", "manufacturer", "product", "serial")
                and isinstance(v, str) and len(v) <= 128 for k, v in d["usb"].items()))
    else:
        require(d["host_commit"] == PIN and d["protocol_scope"] == SCOPE)
        require(d["status"] in ("identified", "unavailable", "mcu-mismatch"))
        require(type(d["bench_protocol_compatible"]) is bool)
        require(d["bench_protocol_compatible"] == passed(d))
        for flag in ("alias_present", "mcu_matches", "source_commit_matches",
                     "app_is_kalico", "dictionary_matches"):
            require(flag not in d or type(d[flag]) is bool)
        for key in ("config_before", "config_after"):
            require(key not in d or valid_config(d[key]))
    require((rc == 0) == passed(d))
    require("error" not in d or isinstance(d["error"], str) and len(d["error"]) <= 300)
    # Strictly reject non-finite numeric values on serialization.
    json.dumps(d, allow_nan=False)
    return d


def fallback(board):
    d = dict(board=board, checked_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
             status="unavailable", protocol_compatible=None, error="Diagnostic did not complete or report was invalid")
    if board == "beacon-revh":
        d.update(scope="USB-enumeration-only", firmware_version=None)
    else:
        d.update(host_commit=PIN, protocol_scope=SCOPE, bench_protocol_compatible=False)
    return d


def read(path):
    if path.stat().st_size > 16384:
        raise ValueError("Oversized report")
    return json.loads(path.read_text())


def aggregate(report, audit):
    boards = {b: read(report / (b + ".json")) for b in BOARDS}
    beacon = read(audit / "beacon-revh.json")
    return dict(stage="phase7g-native-protocol-review",
                host_commit=PIN, protocol_scope=SCOPE,
                boards={b: {"bench_protocol_compatible": passed(d),
                            "status": d["status"],
                            "checked_at": d["checked_at"]} for b, d in boards.items()},
                both_read_only_protocols_passed=all(passed(d) for d in boards.values()),
                beacon_usb_identified=passed(beacon), beacon_protocol_tested=False,
                full_mcu_protocol_tested=False, cross_mcu_scheduling_tested=False,
                pin_mapping_tested=False, hardware_tested=False,
                printer_config_activated=False, operational=False)


def main():
    action, *args = sys.argv[1:]
    if action == "normalize":
        path, board, rc = Path(args[0]), args[1], int(args[2])
        try:
            d = normalize(read(path), board, rc)
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            d = fallback(board)
        path.write_text(json.dumps(d, indent=2, allow_nan=False) + "\n")
    elif action == "passed":
        return 0 if passed(read(Path(args[0]))) else 1
    elif action == "aggregate":
        print(json.dumps(aggregate(Path(args[0]), Path(args[1])), indent=2))
    else:
        raise SystemExit("Unknown action")
    return 0


if __name__ == "__main__":
    sys.exit(main())
