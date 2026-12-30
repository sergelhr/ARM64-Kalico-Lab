#!/usr/bin/env python3
"""Attended repeatable Manta-only Z observation; no live config writes."""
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

HOME=Path('/home/pi')
BASE=HOME/'klipper'
PROFILE=Path('/usr/local/share/ratos-kalico-commissioning')
VERSION='v2026.12.00-1-gd13618c6'
COMMIT='d13618c659f49b1a9235c80a5b16fc4cc6967952'
HASHES={'z-commissioning.cfg':'6370f187ac4e5639b52f1fd17c646c9176d840d21229567cf1248c6c0c0dc93b',
        'ratos_z_jog.py':'fdecb98215f4d8fd83abed62c9f7c72a81e51c26f0f8bd8c567ea2f138a47c85'}
PINS=(('PG9','!PD7','!PG11','PG10'),('PD4','!PD3','!PD6','PD5'),('PC7','!PC8','!PD2','PC6'))
NAMES=tuple('ratos_z_jog z'+str(i) for i in range(3))
BOARDS=('mcu',)
SERIALS=('usb-Klipper_stm32h723xx_btt-manta-m8p-20-if00',)
SENSORS=('temperature_sensor bed_monitor',)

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

def offline_settings(raw):
    """Match the current effective Z config to the previously observed live settings."""
    serial=Path(raw['mcu']['serial']); expected=Path('/dev/serial/by-id')/SERIALS[0]
    require(serial in (expected,Path('/dev/RatOS/btt-manta-m8p-20'))
            and serial.resolve(strict=True)==expected.resolve(strict=True),
            'Current Manta serial differs from the qualified profile')
    settings={}
    for i in range(3):
        n='stepper_z'+(str(i) if i else '')
        z=dict(raw[n]); t=dict(raw['tmc2209 '+n])
        z.setdefault('full_steps_per_rotation',200)
        z.setdefault('gear_ratio',[])
        t.setdefault('uart_address',0)
        t.setdefault('sense_resistor',.11)
        t.setdefault('hold_current',2.0)
        t.setdefault('stealthchop_threshold',0)
        value=str(t.get('interpolate','true')).lower()
        require(value in ('true','yes','on','1','false','no','off','0'),'Invalid interpolate')
        t['interpolate']=value in ('true','yes','on','1')
        t['run_current']=float(t['run_current']);t['hold_current']=float(t['hold_current'])
        settings[n]=z;settings['tmc2209 '+n]=t
    return compare_config(raw,settings)

def offline_snapshot():
    # The first attempt already obtained actual live settings. Reparse current
    # files with the pinned native parser (including includes and SAVE_CONFIG).
    # No MCU object or Klippy process is created for this comparison.
    prior=[]
    for p in HOME.glob('ratos-9d-z-*/phase9d-audit.json'):
        try:
            r=json.loads(p.read_bytes())
            if (r['stage']=='phase9d2-first-z-jog' and r['commanded_mm']==0
                and r['operator_observed'] is False
                and r.get('error')=='Private startup timed out'):
                prior.append((p.stat().st_mtime,p,r))
        except (OSError,ValueError,KeyError):continue
    require(prior,'Missing prior failed startup report with live reference')
    _,p,r=max(prior,key=lambda x:x[0])
    code="""
import sys,json
from types import SimpleNamespace
sys.path.insert(0,sys.argv[1])
from klippy.configfile import PrinterConfig
printer=SimpleNamespace(lookup_object=lambda name:SimpleNamespace(ready_gcode_handlers={'SAVE_CONFIG':None}),
    get_start_args=lambda:{'config_file':sys.argv[2]})
cfg=PrinterConfig(printer).read_main_config().fileconfig
names=['mcu','stepper_z','stepper_z1','stepper_z2','tmc2209 stepper_z','tmc2209 stepper_z1','tmc2209 stepper_z2']
print(json.dumps({s:dict(cfg.items(s)) for s in cfg.sections() if s in names or s.startswith('board_pins')}))
"""
    raw=json.loads(subprocess.check_output([str(HOME/'klippy-env/bin/python'),'-c',code,str(BASE),
         str(HOME/'printer_data/config/printer.cfg')],text=True,timeout=20))
    rows=offline_settings(raw)
    require(json.loads(json.dumps(rows))==r['reference'],'Current Z settings do not exactly match the earlier live reference')
    print('Previous live reference:',p,flush=True)
    return rows

def manta_profile(data):
    # The source profile is SHA256 verified. Remove only the two sections
    # which depend on the absent Orbitool. No new pin or output is introduced.
    import configparser
    text=data.decode()
    for name in ('mcu toolboard_t0','temperature_sensor hotend_monitor'):
        text,count=re.subn(r'(?ms)^\['+re.escape(name)+r'\]\n.*?(?=^\[|\Z)','',text)
        require(count==1,'Unexpected profile format: '+name)
    c=configparser.RawConfigParser(strict=True);c.read_string(text)
    allowed={'mcu','printer','force_move','idle_timeout','temperature_sensor bed_monitor','ratos_z_jog',
             *NAMES,*('tmc2209 '+n for n in NAMES)}
    require(set(c.sections())==allowed and 'toolboard_t0:' not in text,'Unexpected private profile scope')
    return text.encode()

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
    require(len(set(targets))==1,'Wrong Manta identity')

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
            require(params=={'script':'RATOS_Z_ARM CONFIRM=1'} or params=={'script':'RATOS_Z_JOG DISTANCE=0.15'} or params=={'script':'M84'},'Forbidden G-code')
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

def previous_manta_report(rows):
    for p in sorted(HOME.glob('ratos-9d-manta-*/phase9d-audit.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        r=json.loads(p.read_bytes())
        if r.get('stage')!='phase9d2-manta-only-jog':continue
        require(r.get('commanded_mm')==.1 and not r.get('error') and not r.get('disable_error'),
                'Previous Manta jog did not complete cleanly')
        require(r.get('reference')==json.loads(json.dumps(rows)),'Previous reference changed')
        before=r['before']['stepper_enable']['steppers'];after=r['after']['stepper_enable']['steppers']
        require(set(before)==set(after)==set(r['disabled'])==set(NAMES)
                and all(v is False for v in before.values())
                and all(v is True for v in after.values())
                and all(v is False for v in r['disabled'].values()),'Previous enable sequence not verified')
        require(r['after']['ratos_z_jog']['commanded_relative_mm']==.1
                and r['after']['ratos_z_jog']['homed'] is False,
                'Previous relative motion state not verified')
        print('Previous completed 0.10 mm command:',p,flush=True)
        return
    raise RuntimeError('No previous Manta-only audit')

ENTRY = r"""
import hashlib
from pathlib import Path
import sys
entry=Path(sys.argv[1])
sys.path.insert(0,str(entry.parent.parent))
from klippy.extras import ratos_z_jog as z
assert hashlib.sha256(Path(z.__file__).read_bytes()).hexdigest()=='fdecb98215f4d8fd83abed62c9f7c72a81e51c26f0f8bd8c567ea2f138a47c85'
# Change the speed only in this private process, not in the installed module.
z.SPEED=0.1
original=z.ZGroup.get_status
def get_status(self,eventtime):
    result=original(self,eventtime)
    result['solver_mm']={n:float(m.get_commanded_position()) for n,m in zip(z.NAMES,self.steppers)}
    result['scheduled_steps']={n:int(m.get_mcu_position()) for n,m in zip(z.NAMES,self.steppers)}
    return result
z.ZGroup.get_status=get_status
sys.argv=sys.argv[1:]
from klippy.printer import main
main()
"""

def check_step_delta(before,after,expected):
    a=before['ratos_z_jog'];b=after['ratos_z_jog']
    require(set(a['solver_mm'])==set(b['solver_mm'])==set(a['scheduled_steps'])==set(b['scheduled_steps'])==set(NAMES),
            'Missing native stepper solver data')
    for n in NAMES:
        require(math.isclose(b['solver_mm'][n]-a['solver_mm'][n],expected,abs_tol=1e-5),
                'Unexpected solver displacement: '+n)
        require(abs((b['scheduled_steps'][n]-a['scheduled_steps'][n])-round(expected*3200))<=1,
                'Unexpected scheduled step delta: '+n)

def run():
    require(sys.argv[1:] in (['--check'],['--jog']),'Use --check or --jog')
    guard_files()
    ensure_stopped()
    rows=offline_snapshot()
    previous_manta_report(rows)
    print(json.dumps(rows,indent=2),flush=True)
    profile=manta_profile((PROFILE/'z-commissioning.cfg').read_bytes())
    if sys.argv[1:] == ['--check']:
        print('Current on-disk Z configuration matches the previous live reference. Manta-only profile verified. No MCU action.'); return
    require(sys.stdin.isatty(),'Use an attended Pi terminal')
    require(confirm('Verify both heaters electrically isolated and cold (NO hotend sensor in this session), bed safely supported but free to move 0.45 mm, clearance and stable supply; emergency cutoff accessible. Type ISOLATED within 30s:','ISOLATED'),'Cancelled')
    ensure_stopped()
    root=Path(tempfile.mkdtemp(prefix='ratos-9d-repeat-',dir=HOME)); print('Private Z session:',root,flush=True)
    cfg=root/'z.cfg';cfg.write_bytes(profile);cfg.chmod(0o600)
    log=root/'klippy.log'; sock=root/'api.sock'; client=Client(sock)
    entry=root/'slow-entry.py';entry.write_text(ENTRY);entry.chmod(0o600)
    cmd=[str(HOME/'klippy-env/bin/python'),str(entry),str(BASE/'klippy/klippy.py'),str(cfg),'-a',str(sock),'--api-server-file-mode','0600','-I',str(root/'tty'),'-l',str(log)]
    report={'stage':'phase9d3-manta-repeat-jog','reference':rows,'hotend_sensor_monitored':False,'configured_mcus':['mcu'],'commanded_mm':0,'operator_observed':False,'speed_mm_s':0.1,'jogs':[],'homing_tested':False,'operational':False}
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
            require(confirm('Ready, all motors disabled. Watch all three Z screws and have cutoff ready. Type JOG for the first of up to three +0.15 mm synchronized relative jogs (30s):','JOG'),'Jog cancelled')
            require(subprocess.check_output(['systemctl','show','-p','ActiveState','--value','klipper.service'],text=True).strip()=='inactive','Normal service restarted')
            status(client,False)
            armed=True
            client.cmd('RATOS_Z_ARM CONFIRM=1')
            prev=status(client,True);report['armed_before']=prev
            for i in range(3):
                client.cmd('RATOS_Z_JOG DISTANCE=0.15')
                after=status(client,True)
                report['jogs'].append(after)
                require(math.isclose(after['ratos_z_jog']['commanded_relative_mm'],(i+1)*.15,abs_tol=1e-8),'Unexpected commanded offset')
                report['commanded_mm']=(i+1)*.15
                check_step_delta(prev,after,.15)
                print(f'Jog {i+1}/3 complete: +0.15 mm (total {report["commanded_mm"]:.2f} mm). All three native solvers report +0.15 mm.',flush=True)
                prev=after
                if i<2:
                    require(confirm('Verify no binding, uneven movement or abnormal noise. Type NEXT for another +0.15 mm; otherwise stop (20s):','NEXT',20),'Operator stopped after observed jog')
                    status(client,True)
            report['after']=prev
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
