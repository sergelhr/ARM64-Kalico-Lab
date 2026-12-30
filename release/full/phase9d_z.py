#!/usr/bin/env python3
"""Attended first Z-only jog; no homing, heating or live config writes."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import select
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request

HOME=Path('/home/pi')
BASE=HOME/'klipper'
PROFILE=Path('/usr/local/share/ratos-kalico-commissioning')
VERSION='v2026.12.00-1-gd13618c6'
COMMIT='d13618c659f49b1a9235c80a5b16fc4cc6967952'
HASHES={'z-commissioning.cfg':'6370f187ac4e5639b52f1fd17c646c9176d840d21229567cf1248c6c0c0dc93b',
        'ratos_z_jog.py':'fdecb98215f4d8fd83abed62c9f7c72a81e51c26f0f8bd8c567ea2f138a47c85'}
PINS=(('PG9','!PD7','!PG11','PG10'),('PD4','!PD3','!PD6','PD5'),('PC7','!PC8','!PD2','PC6'))
NAMES=tuple('ratos_z_jog z'+str(i) for i in range(3))
BOARDS=('mcu','mcu toolboard_t0')
SERIALS=('usb-Klipper_stm32h723xx_btt-manta-m8p-20-if00','usb-Klipper_stm32f072xb_ldo-orbitool-o2s-t0-if00')
SENSORS=('temperature_sensor bed_monitor','temperature_sensor hotend_monitor')

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def normalize_pin(pin, aliases):
    pin=str(pin).strip()
    flags=pin[:len(pin)-len(pin.lstrip('!^~'))]
    pin=pin.lstrip('!^~')
    if pin.startswith('mcu:'): pin=pin[4:]
    visited=set()
    while pin in aliases:
        require(pin not in visited,'Pin alias cycle')
        visited.add(pin); pin=aliases[pin]
    return flags+pin

def compare_config(raw,settings):
    aliases={}
    for section,opts in raw.items():
        if section=='board_pins' or section.startswith('board_pins '):
            if 'mcu' not in [x.strip() for x in str(opts.get('mcu','mcu')).split(',')]: continue
            for key,vals in opts.items():
                if not key.startswith('aliases'):continue
                for assignment in re.split(r'[,\n]+',str(vals)):
                    if '=' not in assignment:continue
                    k,v=map(str.strip,assignment.split('=',1))
                    require(k not in aliases or aliases[k]==v,'Alias conflict: '+k)
                    aliases[k]=v
    rows={}
    for i,expected in enumerate(PINS):
        n='stepper_z'+(str(i) if i else '')
        z=settings[n]; t=settings['tmc2209 '+n]
        pins=tuple(normalize_pin(x,aliases) for x in (z['step_pin'],z['dir_pin'],z['enable_pin'],t['uart_pin']))
        require(pins==expected,f'{n}: live pins {pins} != profile {expected}')
        for k,v in {'microsteps':64,'full_steps_per_rotation':200,'rotation_distance':4}.items():
            require(float(z[k])==v,f'{n}: {k} changed')
        require(not z.get('gear_ratio'),'Unexpected gear ratio: '+n)
        for k,v in {'run_current':1.1,'sense_resistor':.11,'uart_address':0,'stealthchop_threshold':0}.items():
            require(math.isclose(float(t[k]),v,abs_tol=1e-8),f'{n}: {k} changed')
        require(t.get('interpolate') is False and not t.get('tx_pin') and not t.get('select_pins'),'Unexpected driver settings: '+n)
        rows[n]={'pins':pins,'run_current':t['run_current'],'hold_current_setting':t.get('hold_current'),'rotation_distance':4,'microsteps':64}
    return rows

def live_snapshot():
    fields='configfile=settings,config&extruder=temperature,target,power&heater_bed=temperature,target,power&toolhead=homed_axes'
    with urllib.request.urlopen('http://127.0.0.1:7125/printer/objects/query?'+fields,timeout=10) as r:
        s=json.load(r)['result']['status']
    for h in ('extruder','heater_bed'):
        x=s[h]
        require(0<float(x['temperature'])<40 and x['target']==0 and x['power']==0,'Not cold/inactive: '+h)
    require(s['toolhead']['homed_axes']=='','Expected unhomed machine')
    c=s['configfile']
    return compare_config(c['config'],c['settings'])

def guard_files():
    require(os.getuid()==HOME.stat().st_uid and os.getuid()!=0,'Run as pi, not root')
    require(subprocess.check_output(['git','-C',str(BASE),'rev-parse','HEAD'],text=True).strip()==COMMIT,'Unexpected base Kalico revision')
    for n,h in HASHES.items():
        p=PROFILE/n
        require(p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==h,'Installed profile differs: '+n)
    require((BASE/'klippy/extras/ratos_z_jog.py').resolve()==PROFILE/'ratos_z_jog.py','Wrong Z helper link')
    targets=[]
    for name in SERIALS:
        p=Path('/dev/serial/by-id')/name
        d=p.resolve(strict=True)
        require(p.is_symlink() and stat.S_ISCHR(d.stat().st_mode),'Not a serial device: '+name)
        targets.append(d)
    require(len(set(targets))==2,'Serial devices collide')

def ensure_stopped():
    state=subprocess.check_output(['systemctl','show','-p','ActiveState','--value','klipper.service'],text=True).strip()
    require(state=='inactive','Normal Klipper still running')
    for p in Path('/proc').glob('[0-9]*/cmdline'):
        try: args=p.read_bytes().split(b'\0')
        except OSError: continue
        require(not any(a.endswith(b'/klippy/klippy.py') for a in args),'Another Klippy is running')

class Client:
    def __init__(self,path):self.path=str(path)
    def call(self,method,params=None):
        require(method in ('info','objects/query','gcode/script'),'Forbidden method')
        if method=='gcode/script':
            require(params=={'script':'RATOS_Z_ARM CONFIRM=1'} or params=={'script':'RATOS_Z_JOG DISTANCE=0.1'} or params=={'script':'M84'},'Forbidden G-code')
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
            s.settimeout(8);s.connect(self.path)
            s.sendall(json.dumps({'id':1,'method':method,'params':params or {}}).encode()+b'\x03')
            buf=b''
            while b'\x03' not in buf:
                b=s.recv(65536)
                require(b,'Private API disconnected');buf+=b
                require(len(buf)<1048576,'Private API response too large')
        r=json.loads(buf.split(b'\x03',1)[0])
        require(r.get('id')==1 and 'result' in r,'Private API error: '+str(r)[:300])
        return r['result']
    def cmd(self,script):return self.call('gcode/script',{'script':script})

def status(client,armed=None):
    info=client.call('info')
    require(info['state']=='ready','Private Klippy not ready: '+str(info.get('state_message')))
    fields={n:['temperature'] for n in SENSORS}
    fields.update({n:['app','mcu_version'] for n in BOARDS})
    fields.update({'heaters':['available_heaters'],'toolhead':['homed_axes'],'stepper_enable':['steppers'],'ratos_z_jog':None})
    s=client.call('objects/query',{'objects':fields})['status']
    require(s['heaters']['available_heaters']==[] and s['toolhead']['homed_axes']=='','Unexpected heaters or homing')
    for n in SENSORS:require(0<float(s[n]['temperature'])<40,'Cold sensor not initialized or out of range: '+n)
    for n in BOARDS:require(s[n]['app']=='Kalico' and s[n]['mcu_version']==VERSION,'Wrong firmware: '+n)
    states=s['stepper_enable']['steppers']
    require(set(states)==set(NAMES),'Unexpected stepper set')
    if armed is not None:
        require(all(v is armed for v in states.values()) and s['ratos_z_jog']['armed'] is armed,'Unexpected enable or arm state')
    return s

def confirm(prompt,word,seconds=30):
    print(prompt,flush=True)
    ready,_,_=select.select([sys.stdin],[],[],seconds)
    return bool(ready and sys.stdin.readline().strip()==word)

def run():
    require(sys.argv[1:] in (['--check'],['--jog']),'Use --check or --jog')
    guard_files()
    rows=live_snapshot()
    print(json.dumps(rows,indent=2),flush=True)
    if sys.argv[1:] == ['--check']:
        print('Live configuration matches the dedicated Z profile. No MCU action.'); return
    require(sys.stdin.isatty(),'Use an attended Pi terminal')
    require(confirm('Verify heaters electrically isolated, bed safely supported but free to move 0.1 mm, clearance and stable supply; emergency cutoff accessible. Type ISOLATED within 30s:','ISOLATED'),'Cancelled')
    subprocess.run(['sudo','systemctl','stop','klipper.service'],check=True)
    ensure_stopped()
    root=Path(tempfile.mkdtemp(prefix='ratos-9d-z-',dir=HOME)); print('Private Z session:',root,flush=True)
    cfg=root/'z.cfg';cfg.write_bytes((PROFILE/'z-commissioning.cfg').read_bytes());cfg.chmod(0o600)
    log=root/'klippy.log'; sock=root/'api.sock'; client=Client(sock)
    cmd=[str(HOME/'klippy-env/bin/python'),str(BASE/'klippy/klippy.py'),str(cfg),'-a',str(sock),'--api-server-file-mode','0600','-I',str(root/'tty'),'-l',str(log)]
    report={'stage':'phase9d2-first-z-jog','reference':rows,'commanded_mm':0,'operator_observed':False,'homing_tested':False,'operational':False}
    proc=None;armed=False
    try:
        with (root/'console.log').open('w') as f:
            proc=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
            deadline=time.monotonic()+65; retries=0
            while time.monotonic()<deadline:
                if proc.poll() is not None:
                    require(retries==0 and log.exists() and 'CRC mismatch' in log.read_text(errors='replace')[-24000:],'Private Klippy exited: inspect log')
                    retries+=1;time.sleep(3);sock.unlink(missing_ok=True)
                    proc=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
                try: info=client.call('info')
                except (OSError,RuntimeError): time.sleep(.5);continue
                require(info.get('process_id')==proc.pid and info.get('config_file')==str(cfg),'Wrong process/socket')
                if info['state']=='ready':break
                require(info['state']=='startup','Startup failed: '+str(info.get('state_message')))
                time.sleep(.5)
            else:raise RuntimeError('Private startup timed out')
            time.sleep(3)
            report['before']=status(client,False)
            require(confirm('Ready, all motors disabled. Watch all three Z screws and have cutoff ready. Type JOG for one +0.10 mm synchronized relative jog (30s):','JOG'),'Jog cancelled')
            require(subprocess.check_output(['systemctl','show','-p','ActiveState','--value','klipper.service'],text=True).strip()=='inactive','Normal service restarted')
            status(client,False)
            armed=True
            client.cmd('RATOS_Z_ARM CONFIRM=1');status(client,True)
            client.cmd('RATOS_Z_JOG DISTANCE=0.1')
            report['after']=status(client,True)
            require(math.isclose(report['after']['ratos_z_jog']['commanded_relative_mm'],.1,abs_tol=1e-8),'Unexpected commanded offset')
            report['commanded_mm']=.1
            report['operator_observed']=confirm('Did all three screws move together in the same intended direction, without binding or bed tilt? Type OK only if observed (20s):','OK',20)
    except (Exception,KeyboardInterrupt) as e:
        report['error']=str(e);print('Stopped:',e,file=sys.stderr,flush=True)
    finally:
        if armed:
            try:client.cmd('M84');report['disabled']=status(client,False)['stepper_enable']['steppers']
            except Exception as e:
                report['disable_error']=str(e); print('Disable not verified: use independent cutoff if needed.',file=sys.stderr,flush=True)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        (root/'phase9d-audit.json').write_text(json.dumps(report,indent=2)+'\n')
        print('Report:',root/'phase9d-audit.json',flush=True)
        print('Normal Klipper remains stopped. No homing, heaters or live config writes.',flush=True)
    if report.get('error') or report.get('disable_error') or not report['operator_observed']:sys.exit(1)

if __name__=='__main__':
    try: run()
    except (Exception,KeyboardInterrupt) as e:
        print('Stopped:',e,file=sys.stderr);sys.exit(1)
