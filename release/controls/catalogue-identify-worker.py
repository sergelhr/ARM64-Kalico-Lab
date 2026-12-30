#!/usr/bin/env python3
"""Read-only firmware identification worker, started directly as pi by systemd."""
import json
import os
import pwd
import grp
import socket
import struct
import subprocess
import sys

from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from catalogue import PROFILES, LEGACY
BOARDS = frozenset(b for b,p in PROFILES.items() if p["native_usb"])


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def validate(data):
    require(isinstance(data, dict), "Invalid worker request")
    if data == {"action": "health"}:
        return "health", None
    require(set(data) == {"action", "board"} and data["action"] == "identify"
            and isinstance(data["board"], str) and data["board"] in BOARDS,
            "Only known USB firmware identities may be requested")
    return "identify", data["board"]


def run(data):
    pi = pwd.getpwnam("pi")
    require(os.geteuid() == pi.pw_uid and os.getuid() == pi.pw_uid != 0,
            "Identify worker must run as pi, not root")
    require(grp.getgrnam("dialout").gr_gid in os.getgroups(), "Identify worker lacks dialout group")
    action, board = validate(data)
    env = {"HOME": pi.pw_dir, "USER": pi.pw_name, "LOGNAME": pi.pw_name,
           "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
    if action == "health":
        # Load the prebuilt C module inside the *actual* worker's read-only home.
        # This is only a library import; no serial reader or MCU is instantiated.
        code = ("from klippy import compat; compat.install(); "
                "from klippy import chelper; chelper.get_ffi(); print('native-ready')")
        r = subprocess.run(["/home/pi/klippy-env/bin/python", "-c", code],
                           cwd="/home/pi/klipper", env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=30)
        require(r.returncode == 0 and "native-ready" in r.stdout.splitlines(),
                "Native Kalico C helper unavailable in worker: " + (" ".join(r.stderr.split())[-220:] or "load failed"))
        return {"uid": os.geteuid(), "groups": os.getgroups(), "read_only": True, "native_ready": True}
    # The helper is an identify-only exchange; refuse if the main Kalico service
    # or a manually started private Klippy is still active.
    r = subprocess.run(["/usr/bin/systemctl", "show", "-p", "ActiveState", "--value", "klipper.service"],
                       capture_output=True, text=True, timeout=10)
    require(r.returncode == 0 and r.stdout.strip() == "inactive", "Stop Klipper before USB identification")
    # The outer root broker also checks all /proc command lines and holds its
    # shared firmware lock; the worker never starts/stops a service.
    r = subprocess.run(["/home/pi/klippy-env/bin/python",
                        ("/usr/local/lib/ratos-kalico/firmware_identify.py" if board in LEGACY else
                         "/usr/local/share/ratos-kalico-controls/catalogue-identify.py"), board],
                       cwd=pi.pw_dir, env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=45)
    require(len(r.stdout) <= 16384, "Oversized MCU identification reply")
    if r.stderr.strip():
        print("USB identify helper stderr:", r.stderr[-4000:], file=sys.stderr, flush=True)
    return {"returncode": r.returncode, "stdout": r.stdout, "stderr": r.stderr[-4000:]}


def read_request(conn):
    buf = bytearray()
    while b"\n" not in buf and len(buf) <= 512:
        chunk = conn.recv(512)
        if not chunk:
            break
        buf.extend(chunk)
    require(len(buf) <= 512 and buf.endswith(b"\n") and buf.count(b"\n") == 1, "Invalid worker request framing")
    return json.loads(buf)


def main():
    with socket.socket(fileno=os.dup(0)) as conn:
        conn.settimeout(8)
        try:
            _, peer, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            require(peer == 0, "Identify worker accepts only root broker requests")
            outcome = {"ok": True, **run(read_request(conn))}
        except Exception as exc:
            print("USB identity worker failed:", str(exc), file=sys.stderr, flush=True)
            outcome = {"ok": False, "message": str(exc)[:300]}
        try:
            conn.sendall((json.dumps(outcome)+"\n").encode())
            conn.shutdown(socket.SHUT_WR)
        except OSError:
            pass


if __name__ == "__main__":
    main()
