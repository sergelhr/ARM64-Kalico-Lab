#!/usr/bin/env python3
"""Unprivileged preparation, installation and cold verification of one qualified snapshot."""
import configparser
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import sys
import tempfile
import time

HOME=Path('/home/pi')
LIVE=HOME/'ratos-kalico-live'
CONFIG=HOME/'printer_data/config'
CACHE=Path('/var/lib/ratos-kalico-preview/data/saved-configurations')
# Fresh images install a root-owned marker and keep approval in an initially
# empty, root-owned StateDirectory. Existing incremental installations keep
# their original approval path.
INTEGRATED=Path('/usr/local/share/ratos-kalico-apply/integrated-first-activation')
APPROVAL=(Path('/var/lib/ratos-kalico-apply/approval.json') if INTEGRATED.is_file()
          else Path('/usr/local/share/ratos-kalico-apply/approval.json'))
PIN='d13618c659f49b1a9235c80a5b16fc4cc6967952'
RATOS_PIN='9a820c035a4f112a5c78087ab343b5523be62831'
HOST_MCU='/run/ratos-kalico-host/mcu'
SOCKET=HOME/'printer_data/comms/klippy.sock'
FILES=('RatOS.cfg','ratos-variables.cfg','printer.cfg')
RUNTIME_NAMES={'ratos','named_offsets','ratos_homing','beacon_mesh','beacon_true_zero_correction','beacon_user_z_offset','beacon_adaptive_heat_soak','resonance_generator','fastconfig','ratos_beacon_compat'}
FASTCONFIG_FIXED='c3df05d862b55c2c91a20d342e34b5c6dd2c809392761a8067428049b47c51c3'
PHASE10D_HOMING_SHA='bdbe84e7670bdec7f10761bd4bf40e5c3e0a89431e6f61e60eb524fb3da6de94'
LAYOUT_VERSION='qualified-split-v1'
BASELINE='qualified-effective.cfg'

def require(ok,message):
    if not ok: raise ValueError(message)

def sha(b): return hashlib.sha256(b).hexdigest()

def regular(path,limit=4*1024*1024):
    st=path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size<=limit,'Not a bounded regular file: '+str(path))
    return path.read_bytes()

def plain_dir(p):
    require(p.is_dir() and not p.is_symlink(),'Expected ordinary directory: '+str(p))

def read_json(p): return json.loads(regular(p))

def canonical(bundle):
    require(bundle.get('schema')=='ratos-kalico-phase7h-review-v1' and bundle.get('host_commit')==PIN
            and bundle.get('configurator_commit')==RATOS_PIN and bundle.get('operational') is False
            and bundle.get('printer_config_activated') is False,'Wrong candidate schema/pins')
    files=bundle['files']
    require(isinstance(files,list) and 2<=len(files)<=5,'Invalid candidate files')
    entries={f['fileName']:f['content'] for f in files}
    require(len(entries)==len(files) and {'RatOS.cfg','printer.cfg'}<=set(entries)
            and set(entries)<={'RatOS.cfg','printer.cfg','ratos-variables.cfg','sensorless-homing-x.cfg','sensorless-homing-y.cfg'}
            and all(isinstance(s,str) for s in entries.values()),'Invalid candidate files')
    return sha(json.dumps({'configuration':bundle['configuration'],'files':entries},sort_keys=True,
                          separators=(',',':'),ensure_ascii=False,allow_nan=False).encode())

def validate_rows(rows,allow_initial_zero=False):
    for name in ('extruder','heater_bed'):
        r=rows[name]
        for field in ('target','power'):
            v=r[field];require(type(v) in (float,int) and math.isfinite(v) and v==0,f'{name} {field}={v!r}')
        t=r['temperature']
        require(type(t) in (float,int) and math.isfinite(t) and 0<=t<60 and (t>0 or allow_initial_zero),
                f'{name} invalid/non-cold temperature: {t!r}')
    require(rows['toolhead']['homed_axes']=='','Axes unexpectedly homed')
    for name in ('mcu','mcu toolboard_t0'):
        r=rows[name];require(r['app']=='Kalico' and r['mcu_version'].endswith('-gd13618c6'),'Unexpected firmware: '+name)

def check_report(report):
    require(report.get('stage')=='full-ratos-startup-qualification' and report.get('full_startup_passed') is True
            and report.get('operational') is False and report.get('printer_config_activated') is False
            and report.get('reference_mismatches')==[] and not report.get('error'),'Full startup not qualified')
    cold=report['cold_observation']
    require(cold['good_polls']==8 and cold['required_good_polls']==8,'Missing cold observation')
    require(len(report['polls'])>=8,'Missing actual cold observations')
    for row in report['polls'][-8:]: validate_rows(row)
    require(set(report['runtime_sha256'])==RUNTIME_NAMES,'Runtime inventory differs')
    require(report['runtime_sha256']['fastconfig']==FASTCONFIG_FIXED,
            'Repeat cold qualification with the pre-connect fastconfig correction')
    require(report['runtime_sha256']['ratos_homing']==PHASE10D_HOMING_SHA,
            'Repeat cold qualification with Phase 10D homing')

def saved_path(name):
    require(isinstance(name,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T[0-9Z-]+-[A-Za-z0-9]{6}',name),'Invalid saved snapshot ID')
    p=CACHE/name
    plain_dir(CACHE);plain_dir(p)
    return p/'review.json'

def live_config(raw,session):
    text=raw.decode()
    mappings={str(session/'host-mcu'):HOST_MCU,
              str(session/'gcodes'):str(HOME/'printer_data/gcodes'),
              str(session/'ratos-variables.cfg'):str(CONFIG/'ratos-variables.cfg')}
    for old,new in mappings.items():
        require(text.count(old)==1,'Expected precisely one qualified path '+old)
        text=text.replace(old,new)
    require(str(session) not in text,'Unexpected private-session path')
    return text.encode()


def raw_parser(text):
    # Match the native parser's plain section/option and comment handling;
    # neither interpolation nor external includes are evaluated here. The
    # actual native parse is compared to the full qualified body separately.
    cfg=configparser.RawConfigParser(strict=False,inline_comment_prefixes=('#',';'))
    cfg.read_string('\n'.join(line.split('#',1)[0] for line in text.splitlines()))
    require(not cfg.defaults(),'Unexpected DEFAULT values in configuration')
    return cfg


def profile_section(section):
    return (section.startswith(('pid_profile ','bed_mesh ','skew_correction ','endstop_phase ',
                                'beacon model '))
            or re.fullmatch(r'beacon sensor \S+ model .+',section) is not None)


def calibratable(section,option):
    # Options written by the pinned heater PID profile, probe, endstop,
    # and shaper calibration code. Keep hardware wiring and unrelated safety
    # limits in the generated file unless the original wizard put them in
    # the user's overrides. Model/profile sections belong wholly to the user.
    if profile_section(section): return True
    if re.fullmatch(r'extruder\d*|heater_bed|heater_generic .+',section):
        if option in {'control','smooth_time','max_delta','pid_version','pid_target','pid_tolerance',
                      'pid_kp','pid_ki','pid_kd','inner_pid_kp','inner_pid_ki','inner_pid_kd',
                      'pressure_advance','pressure_advance_smooth_time'}: return True
    if section=='input_shaper' and re.fullmatch(r'(shaper_type|shaper_freq|damping_ratio)(_[xyz])?',option): return True
    if section.startswith('stepper_') and option=='position_endstop': return True
    if (section in {'probe','beacon','bltouch'} or section.startswith(('probe ','beacon sensor '))) and option=='z_offset': return True
    return False


def split_live_config(flattened,original_user):
    # The flattened body was cold-qualified, so split only its effective
    # values; never reintroduce raw (unqualified) original values. Preserve
    # ownership from the wizard's printer.cfg and move calibration defaults
    # out of generated includes, where SAVE_CONFIG cannot replace them.
    full=raw_parser(flattened.decode());original=raw_parser(original_user)
    generated=raw_parser('');personal=raw_parser('')
    for section in full.sections():
        require(not section.startswith('include '),'Expected a flattened qualified body')
        user_keys=set(original.options(section)) if original.has_section(section) else set()
        is_profile=profile_section(section)
        # Preserve the qualified native section ordering even when a normal
        # section's options all belong to printer.cfg. Do not leave a stale
        # empty included profile section when moving a whole saved profile.
        if not is_profile: generated.add_section(section)
        if is_profile: personal.add_section(section)
        for option,value in full.items(section,raw=True):
            if option in user_keys or calibratable(section,option):
                if not personal.has_section(section): personal.add_section(section)
                personal.set(section,option,value)
            else: generated.set(section,option,value)
    def render(cfg):
        out=io.StringIO();cfg.write(out);return out.getvalue()
    return (('# Qualified generated hardware/runtime defaults; do not edit.\n'+render(generated)).encode(),
            ('# Qualified RatOS-Kalico user configuration.\n[include RatOS.cfg]\n\n'
             '# Personal overrides and calibration defaults. SAVE_CONFIG writes here.\n'+render(personal)).encode())


def prepare(session):
    # Runs as pi, never as root. No serial I/O or service operation.
    require(session.parent==HOME and re.fullmatch(r'ratos-full-[a-z0-9_]+',session.name),'Invalid session')
    plain_dir(session)
    report=read_json(session/'full-startup-audit.json');check_report(report)
    src=Path(report['source'])
    require(src==saved_path(src.parent.name),'Unexpected source path')
    raw=regular(src);require(sha(raw)==report['source_sha256'],'Saved configuration changed')
    bundle=json.loads(raw)
    cfg=regular(session/'printer.cfg');require(sha(cfg)==report['private_config_sha256'],'Private configuration changed')
    runtime=session/'kalico';plain_dir(runtime)
    for name,digest in report['runtime_sha256'].items():
        require(sha(regular(runtime/'klippy/extras'/f'{name}.py'))==digest,'Runtime changed: '+name)
    binary=regular(runtime/'out/klipper.elf',32*1024*1024)
    require(binary.startswith(b'\x7fELF'),'Invalid private Linux MCU build')
    require(not LIVE.exists() and not LIVE.is_symlink(),'Live preparation directory already exists')
    LIVE.mkdir(mode=0o700)
    try:
        # A separate persistent runtime avoids altering the pinned original
        # Kalico checkout or its still-guarded extension symlinks.
        shutil.copytree(runtime,LIVE/'runtime',symlinks=True)
        approved=LIVE/'approved';approved.mkdir()
        entries={f['fileName']:f['content'] for f in bundle['files']}
        baseline=live_config(cfg,session)
        generated,personal=split_live_config(baseline,entries['printer.cfg'])
        (approved/BASELINE).write_bytes(baseline)
        (approved/'RatOS.cfg').write_bytes(generated)
        (approved/'printer.cfg').write_bytes(personal)
        (approved/'ratos-variables.cfg').write_text(entries.get('ratos-variables.cfg','[Variables]\n'))
        (approved/'review.json').write_bytes(raw)
        (approved/'full-startup-audit.json').write_text(json.dumps(report,indent=2)+'\n')
        manifest={'bundle_digest':canonical(bundle),'source_sha256':sha(raw),
                  'files':{name:sha(regular(approved/name)) for name in FILES},
                  'layout_version':LAYOUT_VERSION,'qualified_effective_sha256':sha(baseline),
                  'runtime_sha256':report['runtime_sha256'],'host_mcu_sha256':sha(binary),
                  'qualification_session':str(session),'host_commit':PIN}
        (LIVE/'approval.json').write_text(json.dumps(manifest,indent=2)+'\n')
    except BaseException:
        shutil.rmtree(LIVE)
        raise

def verify_approved(snapshot_id):
    plain_dir(LIVE);plain_dir(LIVE/'approved');plain_dir(CONFIG)
    manifest=read_json(APPROVAL)
    require(manifest['host_commit']==PIN and canonical(read_json(saved_path(snapshot_id)))==manifest['bundle_digest'],
            'This selection differs from the qualified configuration. Saved only; requalification required.')
    require(manifest.get('layout_version')==LAYOUT_VERSION and
            manifest.get('runtime_sha256',{}).get('fastconfig')==FASTCONFIG_FIXED and
            manifest.get('runtime_sha256',{}).get('ratos_homing')==PHASE10D_HOMING_SHA,
            'Requalification required for corrected configuration layout')
    require(sha(regular(LIVE/'approved'/BASELINE))==manifest['qualified_effective_sha256'],
            'Qualified effective baseline changed')
    require(sha(regular(LIVE/'approved/review.json'))==manifest['source_sha256'],'Approved bundle changed')
    for name in FILES:
        require(sha(regular(LIVE/'approved'/name))==manifest['files'][name],'Approved file changed: '+name)
    for name,digest in manifest['runtime_sha256'].items():
        require(name in RUNTIME_NAMES and sha(regular(LIVE/'runtime/klippy/extras'/f'{name}.py'))==digest,'Runtime changed: '+name)
    require(sha(regular(LIVE/'runtime/out/klipper.elf',32*1024*1024))==manifest['host_mcu_sha256'],'Host MCU changed')
    return manifest

def atomic(path,data):
    fd,tmp=tempfile.mkstemp(prefix='.ratos-pending-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def rollback():
    plain_dir(CONFIG)
    marker=LIVE/'pending.json'
    if not marker.exists(): return
    record=read_json(marker)
    backup=LIVE/record['backup']
    require(re.fullmatch(r'backup-[a-z0-9_]+',backup.name) and backup.parent==LIVE,'Invalid backup')
    plain_dir(backup)
    for name in FILES:
        dest=CONFIG/name;old=backup/name
        if name in record['existing']:
            if old.is_symlink():
                tmp=CONFIG/('.ratos-restore-'+name)
                require(not tmp.exists() and not tmp.is_symlink(),'Restore temporary exists')
                tmp.symlink_to(os.readlink(old));os.replace(tmp,dest)
            else:
                atomic(dest,regular(old));shutil.copystat(old,dest)
        else:
            dest.unlink(missing_ok=True)
    (LIVE/'installed.json').unlink(missing_ok=True)
    marker.unlink()

def stage(snapshot_id):
    manifest=verify_approved(snapshot_id)
    require(not (LIVE/'pending.json').exists(),'Unfinished transaction: inspect backup before retry')
    require(not (LIVE/'installed.json').exists(),'Already installed; stop and requalify changes separately')
    existing=[]
    backup=Path(tempfile.mkdtemp(prefix='backup-',dir=LIVE))
    for name in FILES:
        old=CONFIG/name
        if old.exists() or old.is_symlink():
            require(old.is_symlink() or old.is_file(),'Not a config file: '+str(old))
            shutil.copy2(old,backup/name,follow_symlinks=False);existing.append(name)
    atomic(LIVE/'pending.json',json.dumps({'backup':backup.name,'existing':existing}).encode())
    try:
        for name in FILES: atomic(CONFIG/name,regular(LIVE/'approved'/name))
        atomic(LIVE/'installed.json',json.dumps({'backup':backup.name,'existing':existing,'bundle_digest':manifest['bundle_digest']}).encode())
    except BaseException:
        rollback();raise

def restore():
    # Local operator only: restore the pre-Apply config after a successful
    # installation, without restarting the previously installed printer.
    import subprocess
    for unit in ('klipper.service','ratos-kalico-host-mcu.service'):
        state=subprocess.check_output(['/usr/bin/systemctl','show','-p','ActiveState','--value',unit],text=True).strip()
        require(state=='inactive','Stop '+unit+' before restoring')
    if not (LIVE/'pending.json').exists():
        record=read_json(LIVE/'installed.json')
        atomic(LIVE/'pending.json',json.dumps(record).encode())
    rollback()

def commit():
    require((LIVE/'installed.json').is_file() and (LIVE/'pending.json').is_file(),'No pending transaction')
    (LIVE/'pending.json').unlink()

class Client:
    def call(self,method,params=None):
        require(method in ('info','objects/query'),'Read-only API')
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
            s.settimeout(4);s.connect(str(SOCKET))
            s.sendall(json.dumps({'id':1,'method':method,'params':params or {}}).encode()+b'\x03')
            buf=b''
            while b'\x03' not in buf:
                b=s.recv(65536);require(b,'API closed');buf+=b
                require(len(buf)<1024*1024,'Oversized API response')
            r=json.loads(buf.split(b'\x03',1)[0]);require(r.get('id')==1 and 'result' in r,'API error')
            return r['result']

def verify_live():
    c=Client();deadline=time.monotonic()+80
    while time.monotonic()<deadline:
        try: state=c.call('info')
        except (OSError,ValueError):time.sleep(.5);continue
        if state.get('state')=='ready':break
        if state.get('state') in ('error','shutdown'):
            raise ValueError(str(state.get('state_message'))[:500])
        time.sleep(.5)
    else: raise ValueError('Live Klippy did not reach Ready')
    rows=[];good=0;initialized=set();deadline=time.monotonic()+10
    objects={'extruder':['temperature','target','power'],'heater_bed':['temperature','target','power'],
             'toolhead':['homed_axes'],'mcu':['app','mcu_version'],'mcu toolboard_t0':['app','mcu_version']}
    try:
        while good<8:
            require(c.call('info').get('state')=='ready','Klippy left Ready')
            r=c.call('objects/query',{'objects':objects})['status'];rows.append(r)
            validate_rows(r,True)
            pending=[]
            for name in ('extruder','heater_bed'):
                if r[name]['temperature']==0:
                    require(name not in initialized,'Sensor returned to zero: '+name);pending.append(name)
                else: initialized.add(name)
            if pending: require(time.monotonic()<deadline,'Cold sensors did not initialize')
            else: good+=1
            time.sleep(1)
        require(c.call('info').get('state')=='ready','Klippy left Ready')
    finally:
        atomic(LIVE/'live-startup.json',json.dumps({'good_polls':good,'polls':rows,'operational':False},indent=2).encode())
    print('Live Kalico Ready; 8 cold observations passed.')

def native_check():
    # Compare actual Kalico parser output from the effective body and the
    # installed include layout before allowing any native startup.
    from types import SimpleNamespace
    sys.path.insert(0,str(LIVE/'runtime'))
    from klippy.configfile import PrinterConfig
    dummy=SimpleNamespace(lookup_object=lambda name:SimpleNamespace(ready_gcode_handlers={'SAVE_CONFIG':None}))
    parser=PrinterConfig(dummy)
    def parse(path):
        c=parser._build_config_wrapper(parser._read_config_file(str(path)),str(path)).fileconfig
        return {section:dict(c.items(section,raw=True)) for section in c.sections()}
    approved=LIVE/'approved'
    require(parse(approved/BASELINE)==parse(approved/'printer.cfg'),'Include layout differs from qualified native configuration')
    generated=parse(approved/'RatOS.cfg')
    require(not any(calibratable(s,k) for s,opts in generated.items() for k in opts)
            and not any(profile_section(s) for s in generated),'Calibration defaults remain in generated config')
    print('Native include-layout comparison passed.')

def wait_host():
    for _ in range(50):
        if Path(HOST_MCU).exists():return
        time.sleep(.2)
    raise ValueError('Linux MCU did not create its device')

def main():
    require(os.getuid()!=0 and os.getuid()==HOME.stat().st_uid,'Run worker as pi')
    action=sys.argv[1]
    if action=='prepare' and len(sys.argv)==3: prepare(Path(sys.argv[2]))
    elif action=='stage' and len(sys.argv)==3: stage(sys.argv[2])
    elif action=='rollback' and len(sys.argv)==2: rollback()
    elif action=='restore' and len(sys.argv)==2: restore()
    elif action=='commit' and len(sys.argv)==2: commit()
    elif action=='verify' and len(sys.argv)==2: verify_live()
    elif action=='check-native' and len(sys.argv)==2: native_check()
    elif action=='wait-host' and len(sys.argv)==2: wait_host()
    else: raise ValueError('Unsupported worker command')
if __name__=='__main__':main()
