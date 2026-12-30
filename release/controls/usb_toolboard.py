"""Scoped native USB identity, bootloader entry and read-back for RatOS-Kalico.

The 1200-baud/DTR transition follows Kalico scripts/flash_usb.py at d13618c6.
Never import or execute a user-writable source tree as root.
"""
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time
from types import SimpleNamespace

PIN = "d13618c659f49b1a9235c80a5b16fc4cc6967952"
BOARD = "ldo-orbitool-o2s-t0"
IDS = {
    BOARD: ("stm32f072xb", "usb-Klipper_stm32f072xb_ldo-orbitool-o2s-t0-if00"),
    "btt-manta-m8p-20": ("stm32h723xx", "usb-Klipper_stm32h723xx_btt-manta-m8p-20-if00"),
}
REPORT = Path("/var/lib/ratos-kalico-firmware-review")
DFU = "/usr/bin/dfu-util"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def runtime_identity(board):
    chip, name = IDS[board]
    byid = Path("/dev/serial/by-id") / name
    target = byid.resolve(strict=True)
    require(byid.is_symlink() and target.parent == Path("/dev") and
            re.fullmatch(r"ttyACM\d+", target.name) and stat.S_ISCHR(target.stat().st_mode),
            "Expected the selected native USB MCU")
    iface = (Path("/sys/class/tty") / target.name / "device").resolve(strict=True)
    usb = iface.parent
    require(re.fullmatch(r"\d+-\d+(?:\.\d+)*", usb.name), "Unknown USB port")
    def attr(name):
        return (usb / name).read_text().strip()
    require((attr("idVendor"), attr("idProduct"), attr("serial"), attr("product")) ==
            ("1d50", "614e", board, chip), "USB descriptor mismatch")
    alias = Path("/dev/RatOS") / board
    require(alias.is_symlink() and alias.resolve(strict=True) == target, "RatOS alias mismatch")
    return str(byid), usb.name, attr("devnum"), target.stat().st_rdev


def no_dfu():
    result = subprocess.run([DFU, "-l"], check=True, capture_output=True, text=True, timeout=10)
    require("Found DFU:" not in result.stdout + result.stderr, "Disconnect any pre-existing DFU device first")


def enter_bootloader(identity):
    # Same 1200-baud request as native Kalico; the exact physical USB
    # port must be checked before AND after the transition.
    port, _, _, dev = identity
    with open(port, "rb", buffering=0) as stream:
        fd = stream.fileno()
        require(os.fstat(fd).st_rdev == dev, "USB device changed before bootloader request")
        fcntl.ioctl(fd, termios.TIOCEXCL)
        fcntl.ioctl(fd, termios.TIOCMBIS, struct.pack("I", termios.TIOCM_DTR))
        settings = termios.tcgetattr(fd)
        settings[4] = settings[5] = termios.B1200
        termios.tcsetattr(fd, termios.TCSANOW, settings)
        try:
            fcntl.ioctl(fd, termios.TIOCMBIC, struct.pack("I", termios.TIOCM_DTR))
        except OSError:
            # Device may disconnect immediately. The subsequent port/DFU
            # identity check, never this exception, determines success.
            pass


def wait_dfu(board, port, scan):
    end = time.monotonic() + 15
    while time.monotonic() < end:
        listing = subprocess.run([DFU, "-l"], check=True, capture_output=True, text=True, timeout=10)
        text = listing.stdout + listing.stderr
        if "Found DFU:" in text:
            return scan(text, board, port)
        time.sleep(.25)
    raise RuntimeError("Board did not enter USB bootloader automatically; no firmware written")


def write_report(board, data):
    require(REPORT.is_dir() and not REPORT.is_symlink() and REPORT.stat().st_uid == 0
            and not REPORT.stat().st_mode & 0o022, "Unsafe report directory")
    with tempfile.NamedTemporaryFile(mode="w", dir=REPORT, delete=False) as out:
        try:
            json.dump(data, out, indent=2)
            out.flush()
            os.fchmod(out.fileno(), 0o644)
            os.replace(out.name, REPORT / (board + ".json"))
        finally:
            Path(out.name).unlink(missing_ok=True)


def identify_request(board):
    require(board in IDS, "Unknown USB identity")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(65)
        conn.connect("/run/ratos-kalico-flash/identify.sock")
        conn.sendall((json.dumps({"action": "identify", "board": board})+"\n").encode())
        buf = bytearray()
        while b"\n" not in buf and len(buf) <= 65536:
            chunk = conn.recv(4096)
            if not chunk:
                break
            buf.extend(chunk)
        require(len(buf) <= 65536 and buf.endswith(b"\n") and buf.count(b"\n") == 1,
                "Invalid USB identity worker reply")
        reply = json.loads(buf)
        require(isinstance(reply, dict), "Invalid USB identity worker response")
        require(reply.get("ok") is True, str(reply.get("message", "Identity service failed"))[:300])
        require(type(reply.get("returncode")) is int and isinstance(reply.get("stdout"), str)
                and isinstance(reply.get("stderr"), str), "Invalid USB identity worker payload")
        return SimpleNamespace(returncode=reply["returncode"], stdout=reply["stdout"], stderr=reply["stderr"])


def probe(board, inactive):
    inactive()
    before = runtime_identity(board)
    # Only the existing identify-only helper, unprivileged pi; no pin commands.
    report = REPORT / (board + ".json")
    report.unlink(missing_ok=True)
    try:
        # The root service cannot change its UID on the target. systemd starts a
        # separate read-only worker directly as pi; the worker socket is root-only.
        r = identify_request(board)
        if r.stderr.strip():
            print("USB identification stderr:", r.stderr[-4000:], file=sys.stderr, flush=True)
        require(len(r.stdout) <= 16384, "Oversized MCU reply")
        try:
            d = json.loads(r.stdout)
        except (ValueError, TypeError):
            detail = " ".join(r.stderr.split())[-220:] or "No JSON reply"
            raise RuntimeError(f"USB identification helper failed (exit {r.returncode}): {detail}") from None
        require(isinstance(d, dict), "Invalid USB identification report")
        if r.returncode != 0 or d.get("status") != "identified":
            detail = " ".join(str(d.get("error", d.get("status", "No identity"))).split())[:220]
            raise RuntimeError(f"USB identification failed (exit {r.returncode}): {detail}")
        require(d["board"] == board and d["host_commit"] == PIN
                and d["mcu"] == IDS[board][0]
                and d["app"] in ("Klipper", "Kalico") and d["alias_present"] is True
                and isinstance(d["version"], str) and 0 < len(d["version"]) <= 128
                and re.fullmatch(r"[0-9a-f]{64}", d["dictionary_sha256"]),
                "MCU identity not confirmed")
        inactive()
        require(runtime_identity(board) == before, "USB device changed during identification")
        d["checked_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        d["usb_port"] = before[1]
        d["source"] = "attended-usb-identify"
        write_report(board, d)
        return d
    except Exception as exc:
        write_report(board, {"board": board, "host_commit": PIN, "status": "unavailable",
                             "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                             "protocol_compatible": None,
                             "error": str(exc)[:300]})
        raise


def wait_runtime(board, port):
    end = time.monotonic() + 20
    while time.monotonic() < end:
        try:
            current = runtime_identity(board)
        except (OSError, RuntimeError):
            time.sleep(.25)
            continue
        require(current[1] == port, "Board returned on a different USB port")
        return current
    raise RuntimeError("Board did not return to native USB; verify physically before retrying")
