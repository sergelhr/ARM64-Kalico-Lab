#!/usr/bin/env python3
"""Migrate a same-machine V-Core 3.2H config backup to Phase 11.2.
Default is preview. No service control, firmware, MCU access, or G-code.
Only printer.cfg is changed on explicit --apply; generated RatOS.cfg is retained.
"""
import argparse
import configparser
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace

HOME=Path.home()
CONFIG=HOME/'printer_data/config'
RUNTIME=HOME/'ratos-kalico-live/runtime'
NAMES=('RatOS.cfg','printer.cfg')
# Existing Phase 10D and Phase 10E runtimes are both valid migration targets.
PIN='bdbe84e7670bdec7f10761bd4bf40e5c3e0a89431e6f61e60eb524fb3da6de94'
LEGACY_10D_PIN='8e47c756e056036393020a5fa50a67c7ead76b8c87a98cfa35f9b33e39edfaa2'
MOTORS=('stepper_x','stepper_x1','stepper_y','stepper_y1','stepper_z','stepper_z1','stepper_z2','extruder')
FANS=('fan','heater_fan toolhead_cooling_fan','controller_fan controller_fan')
PID={'control','pid_version','pid_target','pid_tolerance','pid_kp','pid_ki','pid_kd','inner_pid_kp','inner_pid_ki','inner_pid_kd','smooth_time'}
PROFILE_OPTIONS={
 'beacon model':{'model_coef','model_domain','model_range','model_temp','model_offset'},
 'bed_mesh':{'version','points','x_count','y_count','mesh_x_pps','mesh_y_pps','algo','tension','min_x','max_x','min_y','max_y','ratos_mesh_version','ratos_bed_temp','ratos_mesh_kind','ratos_beacon_probe_method','ratos_chamber_temp','ratos_proximity_mesh_bounds','ratos_notes'},
 'pid_profile':PID|{'pid_profile','pid_profile_version'},
 'skew_correction':{'xy_skew','xz_skew','yz_skew'},
}
LIMIT=2*1024*1024
HEADER='#*# <---------------------- SAVE_CONFIG ---------------------->'


def require(condition,message):
    if not condition: raise ValueError(message)


def sha(data): return hashlib.sha256(data).hexdigest()


def regular(path):
    s=path.lstat();require(stat.S_ISREG(s.st_mode) and s.st_size<=LIMIT,'Expected small regular file: '+str(path))
    return path.read_bytes()


def source_files(archive):
    result={}
    with tarfile.open(archive,'r:*') as tar:
        for item in tar:
            name=item.name.removeprefix('./')
            if name not in {'config/'+n for n in NAMES}: continue
            key=name.split('/')[-1]
            require(key not in result and item.isfile() and item.size<=LIMIT,'Duplicate/invalid archive file: '+name)
            result[key]=tar.extractfile(item).read()
    require(set(result)==set(NAMES),'Backup must contain config/RatOS.cfg and config/printer.cfg')
    return result


def parser(text):
    c=configparser.RawConfigParser(strict=False,inline_comment_prefixes=('#',';'))
    c.read_string('\n'.join(line.split('#',1)[0] for line in text.splitlines()))
    require(not c.defaults(),'Unsupported DEFAULT section')
    return c


def split_save(raw):
    text=raw.decode('utf-8'); require('\x00' not in text and '{!' not in text and '!!include' not in text,'Unsupported template or binary file')
    if HEADER not in text:
        require('#*#' not in text,'Malformed SAVE_CONFIG block')
        return text,''
    require(text.count(HEADER)==1,'Multiple SAVE_CONFIG blocks')
    regular_text,body=text.split(HEADER,1)
    lines=body.splitlines()
    require(len(lines)>=3 and 'DO NOT EDIT' in lines[1] and lines[2].strip()=='#*#','Malformed SAVE_CONFIG header')
    values=[]
    for line in lines[3:]:
        if not line.strip(): continue
        require(line=='#*#' or line.startswith('#*# '),'Unexpected text after SAVE_CONFIG')
        values.append(line[4:])
    require('#*#' not in regular_text,'Malformed SAVE_CONFIG block')
    return regular_text,'\n'.join(values)


def flatten(files):
    # A qualified 10C/10D config has one flattened include. Never read arbitrary
    # paths or execute include templating from a backup archive.
    generated,saved_gen=split_save(files['RatOS.cfg'])
    require(not saved_gen.strip(),'Unexpected generated SAVE_CONFIG')
    main,saved=split_save(files['printer.cfg'])
    g=parser(generated);p=parser(main);a=parser(saved)
    includes=[s for s in p.sections() if s.lower().startswith('include ')]
    require(includes==['include RatOS.cfg'] and p.sections()[0]=='include RatOS.cfg' and not p.options('include RatOS.cfg'),
            'Expected the qualified single include layout (no external includes)')
    p.remove_section(includes[0])
    require(not any(s.lower().startswith('include ') for c in (g,a) for s in c.sections()),'Unexpected nested include')
    full=copy.deepcopy(g)
    for sec in p.sections():
        if not full.has_section(sec): full.add_section(sec)
        for k,v in p.items(sec,raw=True): full.set(sec,k,v)
    # Like native read_main_config: regular values win over an autosave
    # duplicate; autosave fills missing options, not the other way round.
    for sec in a.sections():
        if not full.has_section(sec): full.add_section(sec)
        for k,v in a.items(sec,raw=True):
            if not full.has_option(sec,k):
                full.set(sec,k,v)
                if not p.has_section(sec):p.add_section(sec)
                p.set(sec,k,v)
    return g,p,full


def aliases(c):
    result={}
    for sec in c.sections():
        if sec=='board_pins' or sec.startswith('board_pins '):
            for mcu in c.get(sec,'mcu',fallback='mcu').split(','):
                group=result.setdefault(mcu.strip(),{})
                for pair in c.get(sec,'aliases').split(','):
                    if '=' not in pair: continue
                    k,v=map(str.strip,pair.split('=',1))
                    require(k not in group or group[k]==v,'Conflicting alias '+k);group[k]=v
    return result


def pin(c,sec,key,groups):
    v=c.get(sec,key,fallback=None)
    if v is None:return None
    body=v.strip().lstrip('!^~');flags=v.strip()[:len(v.strip())-len(body)]
    m,p=body.split(':',1) if ':' in body else ('mcu',body)
    visited=set()
    while p in groups.get(m,{}):
        require(p not in visited,'Pin alias cycle');visited.add(p);p=groups[m][p]
    return flags,m,p


def number(v):
    x=float(v);require(math.isfinite(x),'Nonfinite numeric setting');return x


def numbers(v):
    vals=[number(x) for x in re.split(r'[,\s]+',v.strip()) if x]
    require(vals,'Empty numeric list');return vals


def same_hardware(old,new):
    aa,bb=aliases(old),aliases(new)
    for c in (old,new):
        require(c.get('printer','kinematics')=='hybrid_corexy' and c.getboolean('printer','invert_kinematics'),'Expected V-Core hybrid kinematics')
        require(c.has_section('beacon'),'Expected Beacon RevH configuration')
    for sec in ('mcu','mcu toolboard_t0','beacon'):
        require(old.get(sec,'serial')==new.get(sec,'serial'),'Different USB identity: '+sec)
    for sec,key in [('mcu','serial'),('mcu toolboard_t0','serial')]:
        require(('btt-manta-m8p-20' if sec=='mcu' else 'ldo-orbitool-o2s-t0') in new.get(sec,key),'Unexpected board: '+sec)
    for sec in MOTORS:
        for key in ('step_pin','dir_pin','enable_pin'):
            a,b=pin(old,sec,key,aa),pin(new,sec,key,bb)
            require(a is not None and b is not None and (a[1:]==b[1:] if key=='dir_pin' else a==b),'Motor wiring differs: '+sec+'.'+key)
        require(old.getint(sec,'microsteps')==new.getint(sec,'microsteps'),'Microsteps differ: '+sec)
    for sec in ('extruder','heater_bed'):
        for key in ('heater_pin','sensor_pin'):
            a,b=pin(old,sec,key,aa),pin(new,sec,key,bb)
            require(a is not None and a==b,'Heater/sensor wiring differs: '+sec+'.'+key)
        require(old.get(sec,'sensor_type')==new.get(sec,'sensor_type'),'Sensor type differs: '+sec)
        for k in ('pullup_resistor','nozzle_diameter'):
            a,b=old.get(sec,k,fallback=None),new.get(sec,k,fallback=None)
            require(a==b or (a is not None and b is not None and number(a)==number(b)),'Sensor/nozzle setup differs: '+sec+'.'+k)
    return aa,bb


def render(p):
    # Native SAVE_CONFIG requires every line below its header to retain the
    # marker, including empty separators. Keep generated defaults separate.
    regular=copy.deepcopy(p)
    profiles=configparser.RawConfigParser(interpolation=None)
    for section in p.sections():
        if any(section.startswith(kind+' ') for kind in PROFILE_OPTIONS):
            profiles.add_section(section)
            for key,value in p.items(section,raw=True):
                profiles.set(section,key,value)
            regular.remove_section(section)
    b=io.StringIO();regular.write(b)
    text='# Phase 11.2 personal settings — restored from same-machine backup\n[include RatOS.cfg]\n\n'+b.getvalue()
    if profiles.sections():
        saved=io.StringIO();profiles.write(saved)
        text=text.rstrip()+'\n\n'+HEADER+'\n#*# DO NOT EDIT THIS BLOCK OR BELOW. The contents are auto-generated.\n#*#\n'
        text+='\n'.join('#*# '+line if line else '#*#' for line in saved.getvalue().splitlines())+'\n'
    return text.encode()


def migrate(old_files,new_files):
    _,oldp,old=flatten(old_files);g,p,new=flatten(new_files)
    aa,bb=same_hardware(old,new)
    require(new.get('gcode_macro _z_hop','gcode',fallback=new.get('gcode_macro _Z_HOP','gcode',fallback='')).strip()=='RATOS_Z_HOP','Phase 10D _Z_HOP not installed')
    report={'changes':[],'review_required':[],'not_restored':['old runtime, approvals, firmware, relay/UPS, macro code, ratos-variables.cfg (transient state), USB and heater wiring, force_move, z_hop=0']}
    def message(sec,k,reason):report['review_required'].append({'section':sec,'option':k,'reason':reason})
    def set_value(sec,k,v,calibrated=False):
        prev=new.get(sec,k,fallback=None)
        if prev==v:return
        if calibrated and g.has_option(sec,k):
            message(sec,k,'Calibration would conflict with generated RatOS.cfg; not migrated');return
        if not p.has_section(sec):p.add_section(sec)
        p.set(sec,k,v);report['changes'].append({'section':sec,'option':k,'old':prev,'restored':v})
    def allow(sec,k,v):
        previous=new.get(sec,k,fallback=None)
        if k=='dir_pin':
            oldpin,newpin=pin(old,sec,k,aa),pin(new,sec,k,bb)
            require(oldpin[1:]==newpin[1:] and oldpin[0] in ('','!') and newpin[0] in ('','!'),'Invalid direction pin')
            return oldpin[0]+previous.lstrip('!^~')
        if k=='position_max' and previous is not None:require(number(v)<=number(previous),'Would expand newly qualified maximum travel')
        if k=='position_min' and previous is not None:require(number(v)>=number(previous),'Would expand newly qualified minimum travel')
        if k=='max_power' and previous is not None:require(0<number(v)<=number(previous),'Would increase fan power')
        if k in ('rotation_distance','homing_speed','second_homing_speed','homing_retract_speed','cycle_time','tachometer_poll_interval','tachometer_ppr'):
            x=number(v);require(x>0,'Expected positive value')
            if k.endswith('homing_speed') or k=='homing_retract_speed':
                if previous is not None:require(x<=number(previous),'Would increase qualified homing speed')
            if k=='rotation_distance' and previous is not None:
                require(.5*number(previous)<=x<=2*number(previous),'Rotation distance differs substantially')
        elif k in PID:
            if k=='control':require(v.strip().lower()=='pid','Non-PID controller not migrated')
            else:require(number(v)>=0,'Invalid PID parameter')
        elif k in ('hardware_pwm','variable_beacon_contact_z_homing','variable_beacon_contact_start_print_true_zero','variable_beacon_contact_calibrate_model_on_true_zero'):
            require(v.strip().lower() in ('true','false'),'Expected boolean')
        elif k in ('points','mesh_min','mesh_max','z_positions','probe_count'):
            parsed=numbers(v)
            if k in ('mesh_min','mesh_max','probe_count'):require(len(parsed)==2,'Expected two values')
            if k=='probe_count':require(all(x==int(x) and 3<=x<=49 for x in parsed),'Invalid mesh probe count')
        elif k in ('shaper_type','shaper_type_x','shaper_type_y','shaper_type_z'):
            require(v.strip().lower() in {'zv','mzv','zvd','ei','2hump_ei','3hump_ei','none'},'Unknown shaper type')
        elif k=='variable_safe_home_x' or k=='variable_safe_home_y':
            if v.strip().strip('\"\'').lower()!='middle':number(v)
        elif k in ('position_max','position_min','position_endstop','pressure_advance','pressure_advance_smooth_time','z_offset','shutdown_speed','fan_speed','kick_start_time','off_below','max_power','variable_printable_x_max','variable_printable_y_max') or k.startswith(('shaper_freq','damping_ratio')):
            x=number(v)
            if k in ('fan_speed','shutdown_speed','off_below'):require(0<=x<=1,'Invalid fan duty')
            if k.startswith('variable_printable_') and previous is not None:require(x<=number(previous),'Printable dimensions would increase')
        return v
    def setting(sec,key,cal=False):
        if not old.has_option(sec,key):return
        val=old.get(sec,key,raw=True)
        if new.get(sec,key,fallback=None)==val:return
        try:set_value(sec,key,allow(sec,key,val),cal)
        except (ValueError,TypeError) as e:message(sec,key,str(e))
    for sec in MOTORS:
        for key in ('dir_pin','rotation_distance','position_min','position_max','position_endstop','homing_speed','second_homing_speed','homing_retract_speed'):
            setting(sec,key,key=='position_endstop')
    for sec in ('extruder','heater_bed'):
        for key in sorted(PID|({'pressure_advance','pressure_advance_smooth_time'} if sec=='extruder' else set())):setting(sec,key,True)
    for sec in ('beacon','probe','bltouch'):
        if new.has_section(sec):setting(sec,'z_offset',True)
    if new.has_section('input_shaper'):
        for key in ('shaper_type','shaper_type_x','shaper_type_y','shaper_type_z','shaper_freq_x','shaper_freq_y','shaper_freq_z','damping_ratio_x','damping_ratio_y','damping_ratio_z','damping_ratio'):setting('input_shaper',key,True)
    for sec,keys in [('z_tilt',('points',)),('bed_mesh',('mesh_min','mesh_max','probe_count')),('gcode_macro RatOS',('variable_printable_x_max','variable_printable_y_max','variable_safe_home_x','variable_safe_home_y','variable_beacon_contact_z_homing','variable_beacon_contact_start_print_true_zero','variable_beacon_contact_calibrate_model_on_true_zero'))]:
        if new.has_section(sec):
            for key in keys:setting(sec,key)
    # Never rewire fan pins. Only copy settings if all physical pins match.
    for sec in new.sections():
        if not (sec in FANS or sec.startswith('controller_fan ')) or not old.has_section(sec):continue
        if any(pin(old,sec,k,aa)!=pin(new,sec,k,bb) for k in ('pin','enable_pin','tachometer_pin')):
            message(sec,'pins','Fan wiring differs; keep the newly qualified settings');continue
        for key in ('max_power','cycle_time','hardware_pwm','tachometer_ppr','tachometer_poll_interval','shutdown_speed','fan_speed','kick_start_time','off_below'):setting(sec,key)
    # Named calibration profiles only — never arbitrary macro/output sections.
    for sec in old.sections():
        kind=next((k for k in PROFILE_OPTIONS if sec.startswith(k+' ')),None)
        if not kind:continue
        opts=dict(old.items(sec,raw=True))
        if not opts or not set(opts)<=PROFILE_OPTIONS[kind] or g.has_section(sec):
            message(sec,'profile','Unknown profile option or generated conflict; kept for manual review');continue
        try:
            for k,v in opts.items():
                if k=='ratos_notes':
                    require(v.strip() and '\n' not in v and '\r' not in v,'Invalid profile notes')
                elif k=='ratos_proximity_mesh_bounds':
                    bounds=numbers(v.strip().strip('()'))
                    require(len(bounds)==4 and bounds[0]<bounds[2] and bounds[1]<bounds[3],'Invalid proximity bounds')
                elif k in ('algo','ratos_mesh_kind','ratos_beacon_probe_method','control','pid_profile'):
                    require(re.fullmatch(r'[A-Za-z0-9_ .-]+',v.strip()) is not None,'Invalid profile text')
                else:numbers(v)
            if kind=='beacon model':
                require({'model_coef','model_domain','model_range','model_temp'}<=set(opts),'Incomplete Beacon model')
                for key in ('model_domain','model_range'):
                    values=numbers(opts[key]);require(len(values)==2 and values[0]<values[1],'Invalid Beacon '+key)
                require(len(numbers(opts['model_coef']))>=2,'Invalid Beacon coefficient list')
            elif kind=='bed_mesh':
                require({'version','points','x_count','y_count','mesh_x_pps','mesh_y_pps','min_x','max_x','min_y','max_y','algo','tension'}<=set(opts),'Incomplete mesh')
                require(number(opts['version'])==1,'Unsupported mesh profile version')
                require({'ratos_mesh_version','ratos_bed_temp','ratos_mesh_kind','ratos_beacon_probe_method'}<=set(opts),'Missing RatOS Beacon metadata; do not guess temperature or probe method')
                require(number(opts['ratos_mesh_version'])==1,'Unsupported RatOS mesh metadata version')
                nx,ny=number(opts['x_count']),number(opts['y_count'])
                require(nx==int(nx) and ny==int(ny) and 2<=nx<=100 and 2<=ny<=100 and len(numbers(opts['points']))==nx*ny,'Invalid mesh dimensions')
                require(opts['algo'].strip() in ('lagrange','bicubic'),'Invalid mesh algorithm')
                require(number(opts['min_x'])<number(opts['max_x']) and number(opts['min_y'])<number(opts['max_y']),'Invalid mesh bounds')
        except ValueError as e:message(sec,'profile',str(e));continue
        for k,v in opts.items():set_value(sec,k,v,True)
    # Ensure physical limits after merging; do not expand beyond new qualification.
    output=render(p);_,_,merged=flatten({'RatOS.cfg':new_files['RatOS.cfg'],'printer.cfg':output})
    for axis in ('x','y','z'):
        sec='stepper_'+axis
        lo,hi=number(merged.get(sec,'position_min',fallback='0')),number(merged.get(sec,'position_max'))
        require(lo<hi,'Invalid axis envelope: '+axis)
        if merged.has_option(sec,'position_endstop'):require(lo<=number(merged.get(sec,'position_endstop'))<=hi,'Endstop outside migrated envelope: '+axis)
    for key in ('points',):
        if not merged.has_option('z_tilt',key):continue
        coords=numbers(merged.get('z_tilt',key));require(len(coords)%2==0,'Invalid Z tilt points')
        for x,y in zip(coords[::2],coords[1::2]):
            require(number(merged.get('stepper_x','position_min',fallback='0'))<=x<=number(merged.get('stepper_x','position_max')) and number(merged.get('stepper_y','position_min',fallback='0'))<=y<=number(merged.get('stepper_y','position_max')),'Z tilt point outside migrated travel; review old limits/points')
    # Mesh positions are probe coordinates on the Beacon configuration.
    # Native probing uses the configured X/Y offsets to reach the points.
    # Check every corner (including existing profiles) against real XY travel.
    if merged.has_section('bed_mesh'):
        coords=(numbers(merged.get('bed_mesh','mesh_min')),numbers(merged.get('bed_mesh','mesh_max')))
        offsets=[number(merged.get('beacon',axis+'_offset',fallback='0')) for axis in ('x','y')]
        for i,axis in enumerate(('x','y')):
            lo=number(merged.get('stepper_'+axis,'position_min',fallback='0'))
            hi=number(merged.get('stepper_'+axis,'position_max'))
            require(coords[0][i]<coords[1][i], 'Invalid bed mesh envelope')
            require(lo<=coords[0][i]-offsets[i]<=coords[1][i]-offsets[i]<=hi,'Mesh outside migrated tool travel: '+axis)
        for sec in merged.sections():
            if not sec.startswith('bed_mesh '):continue
            for i,axis in enumerate(('x','y')):
                lo=number(merged.get('stepper_'+axis,'position_min',fallback='0'))
                hi=number(merged.get('stepper_'+axis,'position_max'))
                low=number(merged.get(sec,'min_'+axis));high=number(merged.get(sec,'max_'+axis))
                require(lo<=low-offsets[i]<=high-offsets[i]<=hi,'Saved mesh outside migrated tool travel: '+sec)
    require(number(merged.get('ratos_homing','z_hop'))==number(new.get('ratos_homing','z_hop')),'Unexpected Z-hop change')
    return output,report


def native_parse(files):
    # Native pinned config parser only; no printer/MCU or other hardware objects.
    sys.path.insert(0,str(RUNTIME))
    from klippy.configfile import PrinterConfig
    with tempfile.TemporaryDirectory(prefix='ratos-migrate-parse-') as tmp:
        d=Path(tmp)
        for n,b in files.items():(d/n).write_bytes(b)
        dummy=SimpleNamespace(lookup_object=lambda name:SimpleNamespace(ready_gcode_handlers={'SAVE_CONFIG':None}),get_start_args=lambda:{'config_file':str(d/'printer.cfg')})
        c=PrinterConfig(dummy).read_main_config().fileconfig
        return {s:dict(c.items(s,raw=True)) for s in c.sections()}


def stopped():
    state=subprocess.check_output(['systemctl','show','-p','ActiveState','--value','klipper.service'],text=True).strip()
    require(state=='inactive','Stop klipper.service before changing configuration')
    for proc in Path('/proc').glob('[0-9]*/cmdline'):
        try: args=proc.read_bytes().split(b'\0')
        except OSError: continue
        require(not any(a.endswith(b'/klippy/klippy.py') for a in args),'Stop any other Klippy instance before changing configuration')


def atomic(path,data):
    old=path.stat();fd,tmp=tempfile.mkstemp(prefix='.ratos-migrate-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:out.write(data);out.flush();os.fsync(out.fileno());os.fchmod(out.fileno(),stat.S_IMODE(old.st_mode))
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('backup',type=Path,nargs='?');ap.add_argument('--apply',action='store_true');ap.add_argument('--rollback',type=Path)
    a=ap.parse_args();require(os.getuid()!=0,'Run as pi, not root')
    current={n:regular(CONFIG/n) for n in NAMES}
    if a.rollback:
        require(not a.apply and a.backup is None,'Rollback is separate from migration');stopped()
        record=json.loads(regular(a.rollback/'report.json'))
        require(record.get('applied') is True,'Use the directory from an actual applied migration')
        require(sha(current['RatOS.cfg'])==record['generated_sha256'] and sha(current['printer.cfg'])==record['migrated_sha256'],'Configuration changed since migration; do not overwrite new calibrations')
        previous=regular(a.rollback/'printer.before.cfg');require(sha(previous)==record['original_sha256'],'Rollback file changed')
        atomic(CONFIG/'printer.cfg',previous);print('Previous printer.cfg restored; Klipper remains stopped');return
    require(a.backup is not None,'Provide the backup archive')
    require(sha(regular(RUNTIME/'klippy/extras/ratos_homing.py'))in (PIN, LEGACY_10D_PIN),'First finish Phase 11.2 Save & Apply')
    old=source_files(a.backup);output,report=migrate(old,current)
    candidate={'RatOS.cfg':current['RatOS.cfg'],'printer.cfg':output}
    # Compare our effective view with the exact native parser before writing.
    for data in (old,current,candidate):
        _,_,expected=flatten(data);actual=native_parse(data)
        require(actual=={s:dict(expected.items(s,raw=True)) for s in expected.sections()},'Native parser disagrees with migration view')
    report.update(original_sha256=sha(current['printer.cfg']),generated_sha256=sha(current['RatOS.cfg']),migrated_sha256=sha(output),native_parse_passed=True,applied=False)
    dest=Path(tempfile.mkdtemp(prefix='ratos-11.2-migration-',dir=HOME));(dest/'printer.before.cfg').write_bytes(current['printer.cfg']);(dest/'printer.candidate.cfg').write_bytes(output)
    (dest/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2));print('Migration directory:',dest)
    if a.apply:
        stopped();require({n:regular(CONFIG/n) for n in NAMES}==current,'Config changed during review')
        atomic(CONFIG/'printer.cfg',output);report['applied']=True;(dest/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print('Migration applied. RatOS.cfg unchanged. Klipper remains stopped.')
    else:print('Preview only — no configuration changed.')


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,configparser.Error,tarfile.TarError,subprocess.CalledProcessError) as exc:sys.exit('Migration stopped: '+str(exc))
