#!/usr/bin/env python3
"""Fresh-image Save & Apply: explicit attended qualification, then native activation.
All configuration handling, compilation and private device access run as pi in
time-limited transient units. The broker never runs a user program as root.
"""
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import broker

HOME=Path('/home/pi')
LIVE=HOME/'ratos-kalico-live'
CONFIG=HOME/'printer_data/config'
CACHE=Path('/var/lib/ratos-kalico-preview/data/saved-configurations')
QUALIFY=Path('/usr/local/share/ratos-kalico-release/release/full/qualify.py')
WORKER=Path('/usr/local/share/ratos-kalico-apply/worker.py')
PYTHON='/home/pi/klippy-env/bin/python'
STATE=Path('/var/lib/ratos-kalico-apply')
APPROVAL=STATE/'approval.json'
LAN=Path('/etc/nginx/conf.d/ratos-kalico-lan.conf')
SESSION_RE=re.compile(r'/home/pi/ratos-full-[a-z0-9_]+')
require=broker.require


def session_path(value):
    require(isinstance(value,str) and SESSION_RE.fullmatch(value),'Invalid qualification session')
    return Path(value)


def command(action, value, unit):
    props=['ProtectSystem=strict','ProtectHome=read-only','PrivateTmp=yes',
           'NoNewPrivileges=yes','RestrictSUIDSGID=yes','ProtectKernelTunables=yes',
           'ProtectKernelModules=yes','ProtectControlGroups=yes','IPAddressDeny=any',
           'RestrictAddressFamilies=AF_UNIX','UMask=0077','TimeoutStopSec=5',
           'KillMode=control-group']
    env=['--setenv=HOME=/home/pi','--setenv=PATH=/usr/bin:/bin',
         '--setenv=PYTHONDONTWRITEBYTECODE=1']
    if action=='prepare':
        name=broker.validate({'snapshot':value,'isolated':True})
        # The existing qualifier's local pinned-source checks and host MCU
        # build do not contact devices. It also checks systemd inactive state.
        args=(PYTHON,str(QUALIFY),str(CACHE/name/'review.json'),'--outputs-isolated',
              '--relay-isolated','--stable-supply','--prepare-only')
        seconds=175
        # The preflight resolves exact /dev symlinks, so it needs the host
        # device namespace, but must not be able to open physical devices.
        props+=['DevicePolicy=closed','ReadWritePaths=/home/pi']
    elif action=='cold':
        session=session_path(value)
        args=(PYTHON,str(QUALIFY),'--worker',str(session))
        seconds=155
        env+=['--setenv=RATOS_FULL_SANDBOX=1']
        props+=['ReadWritePaths='+str(session),'DevicePolicy=closed',
                'DeviceAllow=char-ttyACM rw','SupplementaryGroups=dialout',
                'InaccessiblePaths=-/run/dbus -/run/systemd/private']
    elif action=='prepare-live':
        args=(PYTHON,str(WORKER),'prepare',str(session_path(value)))
        seconds=45
        props+=['PrivateDevices=yes','ReadWritePaths=/home/pi',
                'InaccessiblePaths=-/run/dbus -/run/systemd/private']
    elif action=='native':
        require(value is None,'Invalid native check request')
        args=(PYTHON,str(WORKER),'check-native')
        seconds=20
        props+=['PrivateDevices=yes','InaccessiblePaths=-/run/dbus -/run/systemd/private']
    else:
        raise ValueError('Unknown qualification action')
    props+=['RuntimeMaxSec='+str(seconds)]
    return (['/usr/bin/systemd-run','--system','--unit='+unit,'--uid=pi','--gid=pi',
             '--wait','--pipe','--collect','--quiet',*env,
             *['--property='+p for p in props],'--',*args],seconds+10)


def run_pi(action,value):
    unit=f'ratos-kalico-first-apply-{os.getpid()}-{action}'
    cmd,timeout=command(action,value,unit)
    try:
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout,
                              env={'HOME':'/root','PATH':'/usr/bin:/bin'})
    except subprocess.TimeoutExpired:
        broker.system('stop',unit+'.service')
        raise RuntimeError('Qualification timed out: '+action)
    if result.returncode:
        detail=(result.stderr+'\n'+result.stdout).strip()
        print('First Apply failed:',action,detail,file=sys.stderr,flush=True)
        raise RuntimeError('Qualification '+action+' failed: '+detail[-350:])
    return result.stdout


def copy_approval(session):
    # Root only accepts one small regular manifest from the just-prepared
    # pi-owned directory, without following symlinks. No root writes to /home.
    uid=pwd.getpwnam('pi').pw_uid
    directory=os.open(LIVE,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        require(os.fstat(directory).st_uid==uid,'Invalid live directory owner')
        fd=os.open('approval.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
        try:
            st=os.fstat(fd)
            require(stat.S_ISREG(st.st_mode) and st.st_uid==uid and 0<st.st_size<=32768,
                    'Invalid generated approval file')
            with os.fdopen(os.dup(fd),'rb') as f: raw=f.read(32769)
            require(0<len(raw)<=32768,'Invalid generated approval length')
        finally: os.close(fd)
    finally: os.close(directory)
    data=json.loads(raw)
    require(data.get('qualification_session')==str(session),'Approval session mismatch')
    require(data.get('host_commit')=='d13618c659f49b1a9235c80a5b16fc4cc6967952'
            and data.get('layout_version')=='qualified-split-v1','Approval revision mismatch')
    st=STATE.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,'Unsafe approval state')
    require(not APPROVAL.exists() and not APPROVAL.is_symlink(),'Existing approval must be reviewed')
    fd,tmp=tempfile.mkstemp(prefix='.approval-',dir=STATE)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),0o644);f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,APPROVAL)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def qualify_first(name):
    # The provisioned direct LAN route is the intended surface. A fresh
    # board has no configuration, qualification or approval from the VM.
    require(LAN.is_file() and not LAN.is_symlink()
            and '# RatOS-Kalico LAN direct HTTP v1' in LAN.read_text(),
            'Set up the Configurator LAN access first.')
    require(broker.system('is-active','nginx')=='active','Configurator LAN proxy is inactive')
    if APPROVAL.is_file() and not APPROVAL.is_symlink():
        # A previous activation may have rolled back. Original binding and
        # live cold-start verification still apply in worker.stage/verify.
        require(LIVE.is_dir() and not LIVE.is_symlink(),'Missing approved live runtime')
        return
    require(not LIVE.exists() and not LIVE.is_symlink(),'Unfinished live preparation; inspect the retained session before retrying.')
    for f in ('printer.cfg','RatOS.cfg'):
        p=CONFIG/f
        require(not p.exists() and not p.is_symlink(),'Existing printer configuration; first activation will not overwrite it.')
    out=run_pi('prepare',name)
    matches=re.findall(r'^Full RatOS session: (/home/pi/ratos-full-[a-z0-9_]+)$',out,re.M)
    require(len(matches)==1,'Qualification did not return one session')
    session=session_path(matches[0])
    try:
        run_pi('cold',str(session))
        run_pi('prepare-live',str(session))
        run_pi('native',None)
        copy_approval(session)
    except Exception as exc:
        raise RuntimeError(f'{exc}; session: {session}') from exc


def activate(data):
    return broker.activate(data,prepare_first=qualify_first)


if __name__=='__main__':
    broker.main(activate)
