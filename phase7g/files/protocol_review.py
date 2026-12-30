#!/usr/bin/env python3
"""Native bench-only MCU read protocol; never instantiate a Printer or configure pins."""
import datetime
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from types import SimpleNamespace

from firmware_identify import BOARDS, HOST_COMMIT, ROOT, identity, classify

# Exact dictionaries from the two locally compiled AND observed Phase 7F MCUs.
EXPECTED = {
    "btt-manta-m8p-20": "86d8decabf66011051b9c343ca9db5ff88c765b9012556536789fc3a8113aeb6",
    "ldo-orbitool-o2s-t0": "9d9e3f93f453357d379e06b8d6b825864b87dc1f980e23896c12f82b509e3f44",
}
SCOPE = "identify-get_config-clocksync-only"
BEACON_ID_PATTERN = "usb-Beacon_Beacon_RevH_*-if00"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def base(board):
    return dict(board=board, host_commit=HOST_COMMIT, checked_at=now(),
                status="unavailable", protocol_compatible=None,
                bench_protocol_compatible=False, protocol_scope=SCOPE)


def check_source():
    actual = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    if actual != HOST_COMMIT:
        raise RuntimeError("Unqualified Kalico source commit")
    # RatOS candidate extras are intentionally patched, but the communication
    # stack must be unmodified from the pinned source.
    subprocess.run(["git", "-C", str(ROOT), "diff", "--quiet", "HEAD", "--",
                    "klippy/compat.py", "klippy/serialhdl.py", "klippy/msgproto.py",
                    "klippy/clocksync.py", "klippy/reactor.py", "klippy/util.py",
                    "klippy/chelper"], check=True)


def check_identity(reader, result, expected_mcu):
    parser = reader.get_msgparser()
    version, build = parser.get_version_info()
    app = parser.get_app_info()
    mcu = parser.get_constant("MCU", "")
    raw = parser.get_raw_data_dictionary()
    if not isinstance(raw, bytes) or not version or not mcu:
        raise RuntimeError("Incomplete MCU dictionary")
    sha = hashlib.sha256(raw).hexdigest()
    result.update(version=version, build=build, app=app, mcu=mcu,
                  dictionary_sha256=sha, expected_dictionary_sha256=EXPECTED[result["board"]])
    result.update(classify(version, app, mcu, expected_mcu))
    result["dictionary_matches"] = sha == EXPECTED[result["board"]]
    result["status"] = "identified" if result["mcu_matches"] else "mcu-mismatch"
    if not all(result[k] for k in ("mcu_matches", "app_is_kalico",
                                  "source_commit_matches", "dictionary_matches")):
        raise RuntimeError("MCU, Kalico source or reviewed dictionary mismatch")


def read_config(reader):
    # The MCU's native read-only status command; NOT allocate_oids/config/finalize.
    reply = reader.send_with_response("get_config", "config")
    keys = ("is_config", "crc", "is_shutdown", "move_count")
    if any(type(reply.get(k)) is not int or reply[k] < 0 for k in keys):
        raise RuntimeError("Malformed native get_config response")
    return {k: reply[k] for k in keys}


def check_idle(status):
    if status["is_config"] != 0 or status["is_shutdown"] != 0:
        raise RuntimeError("MCU is configured or shut down; no reset attempted. Refusing clock review")


def review_session(reader, clock, sync, result):
    initial = read_config(reader)
    result["config_before"] = initial
    check_idle(initial)
    # Native ClockSync.connect performs get_uptime, initial get_clock queries,
    # then schedules periodic get_clock messages. No config writes.
    sync.connect(reader)
    ticks = sync.last_clock
    start = clock.monotonic()
    samples = 0
    for _ in range(5):
        clock.pause(clock.monotonic() + 1.15)
        current = sync.last_clock
        if current > ticks:
            samples += 1
        elif current < ticks:
            raise RuntimeError("MCU clock regressed")
        ticks = current
        if not sync.is_active():
            raise RuntimeError("Native clock synchronization lost responses")
    nominal = sync.mcu_freq
    measured = sync.clock_est[2]
    elapsed = clock.monotonic() - start
    if not all(math.isfinite(x) and x > 0 for x in (nominal, measured, elapsed)):
        raise RuntimeError("Invalid clock estimate")
    error_pct = abs(measured / nominal - 1) * 100
    result.update(clock_hz=round(nominal), estimated_clock_hz=round(measured),
                  clock_error_pct=round(error_pct, 5), clock_progress_windows=samples,
                  observation_seconds=round(elapsed, 2))
    if samples < 4 or error_pct > 1:
        raise RuntimeError("Insufficient clock progression or frequency error > 1%")
    final = read_config(reader)
    result["config_after"] = final
    check_idle(final)
    if initial != final:
        raise RuntimeError("MCU configuration status changed during review")


def run_board(board):
    result = base(board)
    try:
        check_source()
        expected, byid, target, alias_ok = identity(board)
        result.update(expected_mcu=expected, alias_present=alias_ok)
        if not alias_ok:
            raise RuntimeError("Missing or incorrect RatOS alias")
        sys.path.insert(0, str(ROOT))
        from klippy import compat
        compat.install()
        from klippy import reactor, serialhdl, util, clocksync
        from klippy.extras import danger_options
        import serial
        danger_options.DANGER_OPTIONS = SimpleNamespace(log_serial_reader_warnings=False)
        clock = reactor.Reactor()
        reader = serialhdl.SerialReader(clock)
        sync = clocksync.ClockSync(clock)

        def work(eventtime):
            device = None
            try:
                device = serial.Serial(port=None, baudrate=250000, timeout=0, exclusive=True)
                device.dtr = False
                device.rts = False
                device.port = str(byid)
                device.open()
                util.clear_hupcl(device.fileno())
                if not reader._start_session(device):
                    raise RuntimeError("No complete identify response")
                check_identity(reader, result, expected)
                # Record unsolicited firmware fault/reset messages as a failure.
                events = []
                for name in ("shutdown", "is_shutdown", "starting"):
                    reader.register_response(lambda params, n=name: events.append(n), name)
                review_session(reader, clock, sync, result)
                _, _, after, alias_after = identity(board)
                if target != after or not alias_after or events:
                    raise RuntimeError("USB identity changed or firmware fault/reset observed")
                result["bench_protocol_compatible"] = True
            except Exception as exc:
                result["error"] = str(exc)[:300]
            finally:
                try:
                    sync.disconnect()
                finally:
                    try:
                        reader.disconnect()
                        if device is not None and device.is_open:
                            device.close()
                    finally:
                        clock.end()

        clock.register_callback(work)
        try:
            clock.run()
        finally:
            clock.finalize()
    except Exception as exc:
        result["bench_protocol_compatible"] = False
        result["error"] = str(exc)[:300]
    return result


def beacon_usb(pathroot=Path("/dev"), sysroot=Path("/sys")):
    """USB identification only; the Beacon serial device is never opened."""
    result = dict(board="beacon-revh", checked_at=now(), status="unavailable",
                  scope="USB-enumeration-only", firmware_version=None,
                  protocol_compatible=None)
    try:
        matches = sorted((pathroot / "serial/by-id").glob(BEACON_ID_PATTERN))
        if len(matches) != 1:
            raise RuntimeError("Exactly one Beacon Rev H USB device is required")
        byid = matches[0]
        target = byid.resolve(strict=True)
        if (not byid.is_symlink() or target.parent != pathroot
                or not re.fullmatch(r"ttyACM\d+", target.name)
                or not stat.S_ISCHR(target.stat().st_mode)):
            raise RuntimeError("Unexpected Beacon serial identity")
        node = (sysroot / "class/tty" / target.name / "device").resolve(strict=True)
        usb = next((p for p in (node, *node.parents)
                    if (p / "idVendor").is_file() and (p / "idProduct").is_file()), None)
        if usb is None:
            raise RuntimeError("USB device metadata not found")
        metadata = {k: (usb / k).read_text().strip()[:128]
                    for k in ("idVendor", "idProduct", "manufacturer", "product", "serial")
                    if (usb / k).is_file()}
        serial = metadata.get("serial", "")
        if ((metadata.get("idVendor", "").lower(), metadata.get("idProduct", "").lower())
                != ("04d8", "e72b") or not serial
                or byid.name != f"usb-Beacon_Beacon_RevH_{serial}-if00"):
            raise RuntimeError("Beacon USB identity mismatch")
        if byid.resolve(strict=True) != target:
            raise RuntimeError("Beacon USB identity changed")
        result.update(status="usb-identified", usb=metadata, device=target.name)
    except Exception as exc:
        result["error"] = str(exc)[:300]
    return result


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in (*BOARDS, "beacon-revh"):
        raise SystemExit("Expected one known device ID")
    if os.getuid() == 0:
        raise SystemExit("Run as pi only")
    board = sys.argv[1]
    result = beacon_usb() if board == "beacon-revh" else run_board(board)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return 0 if (result.get("bench_protocol_compatible") is True
                 or result["status"] == "usb-identified") else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    sys.exit(main())
