#!/usr/bin/env python3
"""Root broker: one fixed live service startup; all file handling as pi."""
import fcntl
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

ROOT=Path('/usr/local/share/ratos-kalico-apply')
LOCK=Path('/run/ratos-kalico-flash/lock')
UNIT='klipper.service'
HOST='ratos-kalico-host-mcu.service'

def require(ok,msg):
    if not ok: raise ValueError(msg)

def validate(data):
    require(isinstance(data,dict) and set(data)=={'snapshot','isolated'} and data['isolated'] is True
            and isinstance(data['snapshot'],str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T[0-9Z-]+-[A-Za-z0-9]{6}',data['snapshot']),
            'Explicit isolation confirmation and a valid saved snapshot are required')
    return data['snapshot']

def system(*args):
    return subprocess.check_output(['/usr/bin/systemctl',*args],text=True,timeout=25).strip()

def worker_command(args, unit):
    # The sandboxed broker cannot change UID with setpriv. PID 1 starts
    # a separate transient service directly as pi, keeping the broker's
    # existing hardening intact. Only fixed worker actions are accepted.
    require(bool(args) and args[0] in ('stage','verify','commit','rollback'),
            'Unsupported worker action')
    if args[0]=='stage':
        require(len(args)==2,'Missing snapshot')
        validate({'snapshot':args[1],'isolated':True})
    else:
        require(len(args)==1,'Unexpected worker arguments')
    properties=['ProtectSystem=strict','ProtectHome=read-only',
                'ReadWritePaths=/home/pi/ratos-kalico-live /home/pi/printer_data/config',
                'PrivateDevices=yes','PrivateTmp=yes','NoNewPrivileges=yes',
                'UMask=0077','RestrictAddressFamilies=AF_UNIX','IPAddressDeny=any',
                'InaccessiblePaths=-/run/dbus -/run/systemd/private',
                'RuntimeMaxSec='+('105' if args[0]=='verify' else '25'),'TimeoutStopSec=5','KillMode=control-group']
    return ['/usr/bin/systemd-run','--system','--unit='+unit,'--uid=pi','--gid=pi',
            '--wait','--pipe','--collect','--quiet','--setenv=HOME=/home/pi',
            '--setenv=PATH=/usr/bin:/bin',
            *['--property='+p for p in properties],
            '--','/usr/bin/python3','-I',str(ROOT/'worker.py'),*args]

def worker(*args):
    require(bool(args) and args[0] in ('stage','verify','commit','rollback'),'Unsupported worker action')
    unit=f'ratos-kalico-apply-worker-{os.getpid()}-{args[0]}'
    cmd=worker_command(args,unit)
    try:
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=115 if args[0]=='verify' else 35,
                              env={'HOME':'/root','PATH':'/usr/bin:/bin'})
    except subprocess.TimeoutExpired:
        # The transient service may outlive its client. Stop it before
        # any rollback takes place; never leave two workers racing.
        system('stop',unit+'.service')
        raise RuntimeError('Apply worker timed out: '+args[0])
    if result.returncode:
        detail=(result.stderr+'\n'+result.stdout).strip()
        print('Apply worker failed:',args[0],detail,file=sys.stderr,flush=True)
        lines=[line.strip() for line in detail.splitlines() if line.strip()]
        specific=[line for line in lines if line.startswith(('ValueError:','RuntimeError:','PermissionError:','FileNotFoundError:'))]
        raise RuntimeError((specific[-1] if specific else ' | '.join(lines[-3:]) or 'No worker response')[:500])
    return result.stdout.strip()

def acquire_lock():
    s=LOCK.parent.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,'Unsafe firmware lock directory')
    fd=os.open(LOCK,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        s=os.fstat(fd);require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,'Unsafe firmware lock')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);return fd
    except BaseException: os.close(fd);raise

def activate(data, prepare_first=None):
    name=validate(data);fd=acquire_lock()
    try:
        require(system('show','-p','ActiveState','--value',UNIT)=='inactive','Stop Klipper before first isolated activation.')
        require(system('show','-p','ActiveState','--value',HOST)=='inactive','Host MCU already running; inspect before retry')
        for proc in Path('/proc').glob('[0-9]*/cmdline'):
            try:a=proc.read_bytes().split(b'\0')
            except OSError:continue
            require(not any(x.endswith(b'/klippy/klippy.py') for x in a),'Separate Klippy process running')
        if prepare_first is not None:
            # First-image qualification runs under the same firmware/Apply
            # lock and only after the inactive-service checks above.
            prepare_first(name)
        # No writes to user-writable paths as root. No user-supplied command,
        # system unit, config pathname, binary or arbitrary G-code.
        try:
            worker('stage',name)
        except Exception as e:
            try:worker('rollback')
            except Exception as rollback_error:
                raise RuntimeError(f'Stage failed: {e}; rollback failed: {rollback_error}') from e
            raise
        try:
            system('start',UNIT)
            message=worker('verify')
            worker('commit')
        except BaseException:
            # Never restart an old/unqualified printer configuration on error.
            # Do not restore files while the printer process is still running.
            system('stop',UNIT,HOST)
            require(system('show','-p','ActiveState','--value',UNIT)=='inactive','Stop failed; backup retained, no rollback while active')
            worker('rollback')
            raise
        return {'message':message,'activated':True,'operational':False}
    finally:os.close(fd)

def receive(conn):
    buf=b''
    while len(buf)<=512 and b'\n' not in buf:
        part=conn.recv(512)
        if not part:break
        buf+=part
    require(len(buf)<=512 and buf.endswith(b'\n') and buf.count(b'\n')==1,'Invalid request')
    return json.loads(buf)

def main(activate_request=activate):
    require(os.geteuid()==0,'Socket service only')
    os.umask(0o077)
    with socket.socket(fileno=os.dup(0)) as conn:
        conn.settimeout(8)
        try:
            _,uid,_=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            require(uid==pwd.getpwnam('pi').pw_uid,'Invalid peer')
            result={'ok':True,**activate_request(receive(conn))}
        except Exception as e:
            print('Apply refused/failed:',e,file=sys.stderr,flush=True)
            result={'ok':False,'message':str(e)[:500]}
        try:conn.sendall((json.dumps(result)+'\n').encode());conn.shutdown(socket.SHUT_WR)
        except OSError:pass
if __name__=='__main__':main()
