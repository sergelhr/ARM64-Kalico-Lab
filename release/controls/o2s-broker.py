#!/usr/bin/env python3
"""Socket-activated, narrowly scoped native USB MCU operations.

No shell, arbitrary board, path or address. Each request is its own operation;
there is no terminal authorization session. Do not start/stop Klipper.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import socket
import stat
import struct
import subprocess
import sys
import tempfile

# Run with python -I; only import the installed root-owned helpers.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import flash_policy as policy
import usb_toolboard as usb

BOARD = usb.BOARD  # compatibility for the existing toolboard tests
DIRECT_BOARDS = frozenset(("ldo-orbitool-o2s-t0", "btt-manta-m8p-20"))

def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def validate_request(data):
    require(isinstance(data, dict) and isinstance(data.get("board"), str)
            and data["board"] in DIRECT_BOARDS and data.get("confirmed") is True,
            "Only explicitly confirmed supported USB board requests are accepted")
    action = data.get("action")
    if action == "identify":
        require(set(data) == {"action", "board", "confirmed"}, "Unexpected identification fields")
    elif action == "flash":
        require(set(data) == {"action", "board", "confirmed", "sha256"}
                and isinstance(data["sha256"], str)
                and re.fullmatch(r"[a-f0-9]{64}", data["sha256"]), "Invalid candidate hash/request")
    else:
        raise RuntimeError("Unknown firmware operation")
    return action


def acquire_lock():
    # Shares the previous manual helper's lock with all firmware operations.
    root = policy.RUNDIR
    s = root.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022,
            "Unsafe firmware socket directory")
    fd = os.open(root / "lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022,
                "Unsafe firmware lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except Exception:
        os.close(fd)
        raise


def flash(board, sha, pi_uid):
    require(board in DIRECT_BOARDS, "Unsupported direct USB board")
    # Snapshot exact approved candidate and dictionary before touching USB.
    raw = policy.read_candidate(board, sha, pi_uid)
    dictionary = policy.read_file(board, "klipper.dict", pi_uid, 1024, 256*1024)
    d = json.loads(dictionary)
    v = re.search(r"-g([0-9a-f]{7,40})$", d["version"])
    require(d["config"]["MCU"] == usb.IDS[board][0] and v and usb.PIN.startswith(v[1]),
            "Candidate dictionary does not match the selected MCU and pinned source")
    require(d["config"].get("INITIAL_PINS", "") == "", "Candidate declares startup pins; relay-free firmware required")
    expected = hashlib.sha256(dictionary).hexdigest()
    usb.no_dfu()
    runtime = usb.runtime_identity(board)
    prior = usb.probe(board, policy.inactive)
    require(usb.runtime_identity(board) == runtime, "Board changed during identification")
    if prior["app"] == "Kalico" and prior["source_commit_matches"] is True and prior["dictionary_sha256"] == expected:
        return {"message": "Installed Kalico firmware dictionary already matches. No flash needed.", "written": False}
    with tempfile.TemporaryDirectory(prefix="ratos-mcu-") as tmp:
        binary = Path(tmp) / "approved.bin"
        binary.write_bytes(raw)
        os.chmod(binary, 0o600)
        policy.inactive()
        require(usb.runtime_identity(board) == runtime, "Board changed before firmware write")
        usb.no_dfu()
        usb.enter_bootloader(runtime)
        port = runtime[1]
        serial = usb.wait_dfu(board, port, policy.identify)
        policy.inactive()
        require(policy.scan(board, port) == serial, "DFU identity changed before write")
        address, _ = policy.BOARDS[board]
        cmd = [policy.DFU, "-R", "-d", ",0483:df11", "-p", port, "-S", ","+serial, "-a", "0",
               "-s", f"0x{address:08x}:leave", "-D", str(binary)]
        r = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=100)
        print(r.stdout+r.stderr, file=sys.stderr, flush=True)
        require(r.returncode == 0 or "File downloaded successfully" in r.stdout+r.stderr,
                "USB download failed. Inspect the controller before retrying.")
        usb.wait_runtime(board, port)
        report = usb.probe(board, policy.inactive)
        require(report["app"] == "Kalico" and report["source_commit_matches"] is True
                and report["dictionary_sha256"] == expected,
                "Board reconnected but firmware source or dictionary differs")
        return {"message": "Firmware written and verified: Kalico "+report["version"]+". Klipper remains stopped.", "written": True}


def dispatch(data, uid):
    action = validate_request(data)
    lock = acquire_lock()
    try:
        policy.inactive()
        if action == "identify":
            report = usb.probe(data["board"], policy.inactive)
            return {"message": "Detected "+report["app"]+" "+report["version"]+".", "written": False}
        return flash(data["board"], data["sha256"], uid)
    finally:
        os.close(lock)


def receive(conn):
    buf = bytearray()
    while b"\n" not in buf and len(buf) <= 512:
        chunk = conn.recv(512)
        if not chunk:
            break
        buf.extend(chunk)
    require(len(buf) <= 512 and buf.endswith(b"\n") and buf.count(b"\n") == 1, "Invalid request")
    return json.loads(buf)


def main():
    require(os.geteuid() == 0, "Root socket service only")
    os.umask(0o077)
    uid = pwd.getpwnam("pi").pw_uid
    with socket.socket(fileno=os.dup(0)) as conn:
        conn.settimeout(8)
        try:
            _, peer, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            require(peer == uid, "Wrong socket caller")
            data = receive(conn)
            outcome = {"ok": True, **dispatch(data, uid)}
        except Exception as exc:
            print("USB board operation refused/failed:", str(exc), file=sys.stderr, flush=True)
            outcome = {"ok": False, "message": str(exc)[:300]}
        try:
            conn.sendall((json.dumps(outcome)+"\n").encode())
            conn.shutdown(socket.SHUT_WR)
        except OSError:
            pass

if __name__ == "__main__":
    main()
