"""Root-only health check of the actual worker UID/groups; never opens USB."""
import grp
import json
import os
import pwd
import socket
import sys

assert os.geteuid() == 0
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
    conn.settimeout(40)
    conn.connect("/run/ratos-kalico-flash/identify.sock")
    conn.sendall(b'{"action":"health"}\n')
    d=json.loads(conn.makefile("rb").readline(4096))
assert d["ok"] is True and d["uid"] == pwd.getpwnam("pi").pw_uid != 0, d
assert grp.getgrnam("dialout").gr_gid in d["groups"] and d["read_only"] is True and d["native_ready"] is True,d
print("USB identity worker runs as pi with dialout and native C helper loaded; no device accessed.")
