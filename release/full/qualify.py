#!/usr/bin/env python3
"""Start the *full* selected RatRig configuration in a private, attended session.
No live config replacement, no G-code requests, no automatic firmware or relay
control. Physical output isolation is required for the native MCU setup.
"""
import argparse, ast, hashlib, io, json, math, os, re, shutil, socket, stat, subprocess, sys, tempfile, time
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'phase7h'))
import audit_candidate as audit
HOST=Path('/home/pi/klipper'); RATOS=Path('/home/pi/ratos-configurator'); BEACON=Path('/home/pi/beacon_klipper')
ENV=Path('/home/pi/klippy-env/bin/python')
CACHE=Path('/var/lib/ratos-kalico-preview/data/saved-configurations')
RUNTIME={
 'ratos':('RatOS','Phase 7B preview: RatOS live activation is not qualified','36c240d6aceed9a842faa191b5e842c3b98a3acfeb73382ddac50641020dc1c1'),
 'named_offsets':('NamedOffsetManager','Phase 7B preview: named offsets live activation is not qualified','a90017c8a539baf60447875054f5f165d59f971df10f0f251ddaba8d8f7a6765'),
 'ratos_homing':('RatOSHoming','Phase 7C preview: RatOSHoming live activation is not qualified','88a3c76539b98b6a36a3737f55c378e3ee036e42093da34cf31614a6b610e476'),
 'beacon_mesh':('BeaconMesh','Phase 7C preview: BeaconMesh live activation is not qualified','b69c55964e6042643dab78515fc7187f577c2e7d42087a6acb129bf6ac631abd'),
 'beacon_true_zero_correction':('BeaconTrueZeroCorrection','Phase 7C preview: BeaconTrueZeroCorrection live activation is not qualified','9bbfd264d7f29a9f7765a36551c665552bdecea89c76c62cb82f8f679a868be1'),
 'beacon_user_z_offset':('BeaconUserZOffsetManager','Phase 7C preview: BeaconUserZOffsetManager live activation is not qualified','6905895d25b5d5bd18b5b9e86a345a40a652e73688bff3f7115eb31c9a218453'),
 'beacon_adaptive_heat_soak':('BeaconAdaptiveHeatSoak','Phase 7C preview: BeaconAdaptiveHeatSoak live activation is not qualified','832832bb4c6192d5a0321018bbcd9f284e22947650f7cf19262e468459432d87'),
 'resonance_generator':('ResonanceGenerator','Phase 7C preview: ResonanceGenerator live activation is not qualified','dff6ee2831827194bca5c1b3d5959adb5fa2ea8aa3e9bfe83e0fb58d01ec6f89'),
}
UNGUARDED={'fastconfig':'0d55e1d7641257bb4aa251f737864fe0cae0ba42391314a813d19bfdb5da3397','ratos_beacon_compat':'3b8d4ec408c91db6c2e2861b501abb3177b4458b54c3d7477c78ee6346caf3c8'}
FANS={
 'fan':{'pin':'toolboard_t0:PB0','enable_pin':'toolboard_t0:PB14','tachometer_pin':'^toolboard_t0:PA14','tachometer_ppr':'2','tachometer_poll_interval':'0.0005','cycle_time':'0.00004','hardware_pwm':'False','shutdown_speed':'0','max_power':'1.0'},
 'heater_fan toolhead_cooling_fan':{'pin':'!toolboard_t0:PB15','tachometer_pin':'^toolboard_t0:PB12','tachometer_ppr':'2','tachometer_poll_interval':'0.0005','cycle_time':'0.0001','hardware_pwm':'False','shutdown_speed':'0','max_power':'0.5'},
}

def req(ok,msg):
    if not ok: raise ValueError(msg)

def sha(raw): return hashlib.sha256(raw).hexdigest()

def unguard(raw, cls, message):
    text=raw.decode(); tree=ast.parse(text)
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='load_config']
    req(len(nodes)==1,'Expected one load_config'); n=nodes[0]
    req(len(n.body)==1 and isinstance(n.body[0],ast.Raise) and message in ast.get_source_segment(text,n.body[0]),'Unexpected loader guard')
    req(any(isinstance(x,ast.ClassDef) and x.name==cls for x in tree.body),'Class missing')
    lines=text.splitlines(keepends=True); line=n.body[0]; indent=lines[line.lineno-1][:line.col_offset]
    lines[line.lineno-1:line.end_lineno]=[indent+f'return {cls}(config)\n']
    out=''.join(lines); ast.parse(out); return out

def stopped():
    state=subprocess.check_output(['systemctl','show','-p','ActiveState','--value','klipper.service'],text=True).strip()
    req(state=='inactive','Stop normal Klipper first')
    for p in Path('/proc').glob('[0-9]*/cmdline'):
        try: args=p.read_bytes().split(b'\0')
        except OSError: continue
        req(not any(x.endswith(b'/klippy/klippy.py') for x in args),'Another Klippy process is running')

def guard():
    req(os.getuid()!=0 and os.getuid()==Path('/home/pi').stat().st_uid,'Run as pi')
    for p,pin in [(HOST,audit.HOST),(RATOS,audit.CONFIGURATOR),(BEACON,'3ccd2e6ef943406d1819cf9aaeedeec1fe78030c')]:
        req(subprocess.check_output(['git','-C',str(p),'rev-parse','HEAD'],text=True).strip()==pin,'Wrong pinned source: '+str(p))
    stopped()

def snapshot(path):
    if path is None:
        dirs=[p for p in CACHE.iterdir() if p.is_dir() and not p.is_symlink() and (p/'review.json').is_file() and not p.name.startswith('.')]
        req(dirs,'Save configuration on Pi in wizard first'); path=max(dirs,key=lambda p:p.name)/'review.json'
    path=Path(path).expanduser().absolute(); req(path.is_file() and not path.is_symlink() and path.stat().st_size<=2097152,'Invalid review file')
    raw=path.read_bytes(); bundle=json.loads(raw); contents=audit.validate_bundle(bundle)
    return path,bundle,contents,sha(raw)

def remove_legacy_mesh_logging(cfg):
    # RatOS's Beacon template sets log_points: False. The pinned Kalico
    # bed_mesh module has no such logging option. Do not ignore other
    # options, or a request to enable optional point logging.
    if not cfg.has_option('bed_mesh','log_points'):
        return []
    req(cfg.getboolean('bed_mesh','log_points') is False,
        'RatOS bed_mesh.log_points=True is not supported by this Kalico')
    cfg.remove_option('bed_mesh','log_points')
    return [{'section':'bed_mesh','option':'log_points','previous':'False',
             'action':'remove unsupported disabled logging option'}]


# The Phase 7C guarded source stays unchanged; only the private qualified
# runtime gets this versioned, hash-pinned replacement and paired macros.
PHASE10D_HOMING_SHA = 'bdbe84e7670bdec7f10761bd4bf40e5c3e0a89431e6f61e60eb524fb3da6de94'


def patch_homing_macros(cfg):
    # Native ConfigParser has already removed comments and expanded includes.
    # Do not silently overwrite an operator's customized macro.
    def section(name):
        matches = [s for s in cfg.sections() if s.lower() == name.lower()]
        req(len(matches) <= 1, 'Duplicate macro '+name)
        return matches[0] if matches else None
    def lines(body):
        return [v.strip() for v in body.splitlines() if v.strip() and not v.lstrip().startswith('#')]
    hop = section('gcode_macro _Z_HOP')
    req(hop is not None and cfg.has_section('ratos_homing'), 'Missing RatOS homing macros')
    old = cfg.get(hop, 'gcode', raw=True)
    expected = [
        '{% set z_hop = printer.fastconfig.config.ratos_homing.z_hop|float %}',
        '{% set z_hop_speed = printer.fastconfig.config.ratos_homing.z_hop_speed|float * 60 %}',
        'G0 Z{z_hop} F{z_hop_speed}',
    ]
    req(lines(old) == expected, 'Unexpected _Z_HOP macro; review custom definition before qualification')
    calibration = section('gcode_macro BEACON_INITIAL_CALIBRATION')
    private = 'gcode_macro _RATOS_BEACON_INITIAL_CALIBRATION'
    if calibration:
        req(section(private) is None, 'Initial Beacon calibration wrapper already present')
        body = cfg.get(calibration, 'gcode', raw=True)
        required = ['MAYBE_HOME X=True Y=True', 'G90', '_MOVE_TO_SAFE_Z_HOME',
                    'BEACON_AUTO_CALIBRATE SKIP_MULTIPOINT_PROBING=1', '_Z_HOP']
        sequence = lines(body)
        req(all(sequence.count(line) == 1 for line in required)
            and [sequence.index(line) for line in required] == sorted(sequence.index(line) for line in required),
            'Unexpected initial Beacon calibration sequence')
        req(not cfg.has_option(calibration, 'rename_existing'), 'Unexpected Beacon macro alias')
        cfg.add_section(private)
        cfg.set(private, 'gcode', body)
        cfg.set(calibration, 'gcode', 'RATOS_BEACON_INITIAL_CALIBRATION {rawparams}')
    cfg.set(hop, 'description', 'Lift referenced Z in machine coordinates: G90 to at least z_hop, G91 by z_hop; never lower Z')
    cfg.set(hop, 'gcode', 'RATOS_Z_HOP')
    return [{'section':hop,'action':'Phase 10D native mode-safe Z hop'},
            *([{'section':calibration,'action':'Phase 10D preserve positioning mode around Beacon calibration'}] if calibration else [])]


def effective_config(cfg,session,compatibility_changes=None):
    changes=remove_legacy_mesh_logging(cfg)
    changes.extend(patch_homing_macros(cfg))
    if compatibility_changes is not None: compatibility_changes.extend(changes)
    # Use the actual native-parsed configuration, preserving all sections and macros.
    # Flatten to one private file: no live includes and no absolute write paths to real data.
    req(cfg.has_section('ratos') and cfg.has_section('beacon'),'Full RatOS + Beacon configuration required')
    req(set(s for s in cfg.sections() if s=='mcu' or s.startswith('mcu '))=={'mcu','mcu toolboard_t0','mcu rpi'},'Unexpected MCU inventory')
    for s,path in audit.BY_ID.items():
        cfg.set(s,'serial',audit.beacon_path() if s=='beacon' else path)
    cfg.set('mcu rpi','serial',str(session/'host-mcu'))
    req(not any('printer_power' in s.lower() or 'power_loss' in s.lower() or 'ups' in s.lower() for s in cfg.sections() if s.startswith(('output_pin','gcode_button','output_pin '))),'Power relay/UPS configuration must be reviewed separately')
    # Use the tested 12 V-limited fan settings (not the generated 100% hotend fan).
    for sec,opts in FANS.items():
        req(cfg.has_section(sec),'Missing expected fan '+sec)
        for k,v in opts.items(): cfg.set(sec,k,v)
    # RatOS needs these Mainsail objects; add them if the fresh generated config omits them.
    for sec in ('virtual_sdcard','display_status','pause_resume'):
        if not cfg.has_section(sec): cfg.add_section(sec)
    cfg.set('virtual_sdcard','path',str(session/'gcodes'))
    req(cfg.has_section('save_variables'),'Missing save_variables')
    cfg.set('save_variables','filename',str(session/'ratos-variables.cfg'))
    # Retain delayed initialization and commands for real lifecycle validation.
    # No user G-code is sent by this test client; physical isolation is mandatory.
    out=io.StringIO(); cfg.write(out); return out.getvalue()

def add_unused_config_diagnostics(target):
    # Diagnostic only. The original validator still throws on every invalid
    # section/option. Report the full set before its first error to avoid
    # repeated startup attempts for one unsupported option at a time.
    path=target/'klippy/configfile.py'
    text=path.read_text()
    anchor='        valid_sections = {s for s, o in access_tracking}\n'
    req(text.count(anchor)==1,'Unexpected native unused-option validator')
    extra='''        if error_on_unused:
            invalid_sections = [s.lower() for s in fileconfig.sections()
                                if s.lower() not in valid_sections and s.lower() not in objects]
            invalid_options = [(s.lower(), o.lower()) for s in fileconfig.sections()
                               if s.lower() != "constants" for o in fileconfig.options(s)
                               if (s.lower(), o.lower()) not in access_tracking]
            if invalid_sections or invalid_options:
                logging.warning("FULL_RATOS_INVALID sections=%s options=%s",
                                invalid_sections, invalid_options)
'''
    updated=text.replace(anchor,anchor+extra,1);ast.parse(updated);path.write_text(updated)


def patch_fastconfig(raw):
    # Moonraker may subscribe during klippy:connect, before the fastconfig
    # event handler runs (notably while Beacon is connecting). Do not cache
    # that incomplete state and do not expose mutable/pending save data.
    text=raw.decode()
    pattern=r'(?m)^([ \t]+)raise RuntimeError\(f"\{self\.name\}: get_status called before initialization!"\)[ \t]*$'
    matches=list(re.finditer(pattern,text))
    req(len(matches)==1,'Unexpected fastconfig pre-connect status guard')
    m=matches[0]
    replacement='\n'.join(m[1]+line for line in (
        "pconfig = self._printer.lookup_object('configfile')",
        "now = self._printer.get_reactor().monotonic() if eventtime is None else eventtime",
        "status = copy.deepcopy(pconfig.get_status(now))",
        "status.pop('save_config_pending', None)",
        "status.pop('save_config_pending_items', None)",
        "return status",
    ))
    out=text[:m.start()]+replacement+text[m.end():]
    ast.parse(out)
    return out.encode()


def patch_beacon_mesh_metadata(text):
    # Native check_unused_options runs before klippy:connect and before
    # _BEACON_MESH_INIT. Consume the explicit RatOS profile metadata during
    # construction; the existing delayed loader still performs typed parsing,
    # profile validation and warnings. Never relax the native unused check.
    anchor='\t\tself._cotemporal_probing_helper = CotemporalProbingHelper(self.config)\n'
    req(text.count(anchor)==1,'Unexpected Beacon mesh constructor')
    patch='''\t\t# RatOS-Kalico early mesh metadata registration
\t\tfor profile in config.get_prefix_sections("bed_mesh "):
\t\t\tfor option in (
\t\t\t\t"ratos_mesh_version",
\t\t\t\t"ratos_bed_temp",
\t\t\t\t"ratos_mesh_kind",
\t\t\t\t"ratos_beacon_probe_method",
\t\t\t\t"ratos_chamber_temp",
\t\t\t\t"ratos_proximity_mesh_bounds",
\t\t\t\t"ratos_notes",
\t\t\t):
\t\t\t\tprofile.get(option, None)
'''
    req('# RatOS-Kalico early mesh metadata registration' not in text,'Duplicate Beacon metadata correction')
    out=text.replace(anchor,anchor+patch,1); ast.parse(out); return out


def patch_phase11_restart(target):
    """Order Beacon reset ahead of the Manta, wait for USB settling, retain CRC rejection."""
    path=target/'klippy/mcu.py'
    raw=path.read_text()
    anchor='        printer.register_event_handler(\n            "klippy:firmware_restart", self._firmware_restart\n        )'
    req(raw.count(anchor)==1,'Unexpected native MCU reset handler')
    extra="""
        # A Manta reset may transiently remove the USB hub carrying Beacon.
        # Send Beacon's reset while its transport is still present.
        if self._name == "beacon":
            handlers = printer.event_handlers["klippy:firmware_restart"]
            handlers.insert(0, handlers.pop())
"""
    raw=raw.replace(anchor,anchor+extra,1)
    anchor='                    raise error(\n                        "Failed automated reset of MCU \'%s\'" % (self._name,)\n                    )'
    req(raw.count(anchor)==1,'Unexpected native CRC guard')
    raw=raw.replace(anchor,'                    logging.warning("MCU %s retained config after firmware restart: reported CRC=%08x local cached CRC=%08x", self._name, config_params["crc"], self._config_crc)\n'+anchor,1)
    ast.parse(raw); path.write_text(raw)
    path=target/'klippy/printer.py'; raw=path.read_text()
    anchor='            if run_result == "firmware_restart":\n                self.send_event("klippy:firmware_restart")\n            self.send_event("klippy:disconnect")'
    req(raw.count(anchor)==1,'Unexpected native printer restart sequence')
    extra="""
            if run_result == "firmware_restart":
                # USB kernels/hubs can re-enumerate after the reset commands.
                # Do not reconnect immediately to stale device nodes. No reset retry.
                import glob
                previous = None
                stable = 0
                for attempt in range(40):
                    time.sleep(0.5)
                    ports = []
                    for entry in sorted(glob.glob("/dev/serial/by-id/*")):
                        try:
                            st = os.stat(entry)
                            ports.append((entry, os.path.realpath(entry), st.st_ino))
                        except OSError:
                            continue
                    stable = stable + 1 if ports and ports == previous else 0
                    previous = ports
                    if attempt >= 15 and stable >= 5:
                        break
                logging.info("RatOS-Kalico USB settling: %d devices; stable windows=%d", len(previous or []), stable)
"""
    prefix="""            if run_result == "firmware_restart":
                import glob
                expected_usb = set(glob.glob("/dev/serial/by-id/*"))
"""
    extra=extra.replace('if run_result == "firmware_restart":','if run_result == "firmware_restart" and expected_usb:',1)
    extra=extra.replace('                import glob\n','')
    extra=extra.replace('if attempt >= 15 and stable >= 5:', 'if attempt >= 15 and stable >= 5 and expected_usb.issubset({p[0] for p in ports}):')
    raw=raw.replace(anchor,prefix+anchor+extra,1)
    ast.parse(raw); path.write_text(raw)

def clone_runtime(session):
    target=session/'kalico'
    subprocess.run(['git','clone','--quiet','--local','--no-hardlinks','--no-checkout',str(HOST),str(target)],check=True)
    subprocess.run(['git','-C',str(target),'checkout','--quiet','--detach',audit.HOST],check=True)
    add_unused_config_diagnostics(target)
    patch_phase11_restart(target)
    extras=target/'klippy/extras'; sources=RATOS/'configuration/klippy'; hashes={}
    for name,(cls,msg,expected) in RUNTIME.items():
        p=sources/(name+'.py'); raw=p.read_bytes(); req(sha(raw)==expected,'Audited source changed: '+name)
        req((HOST/'klippy/extras'/p.name).resolve()==p.resolve(),'Live extension link mismatch: '+name)
        dest=extras/p.name; req(not dest.exists() and not dest.is_symlink(),'Native extension collision: '+name)
        if name == 'ratos_homing':
            # Still require the exact guarded input and checked loader above.
            unguard(raw,cls,msg)
            replacement=(HERE/'ratos_homing_phase10d.py').read_bytes()
            req(sha(replacement)==PHASE10D_HOMING_SHA,'Phase 10D homing source changed')
            ast.parse(replacement)
            dest.write_bytes(replacement)
        else:
            text=unguard(raw,cls,msg)
            if name=='beacon_mesh': text=patch_beacon_mesh_metadata(text)
            dest.write_text(text)
        hashes[name]=sha(dest.read_bytes())
    for name,expected in UNGUARDED.items():
        p=sources/(name+'.py'); raw=p.read_bytes(); req(sha(raw)==expected,'Audited helper changed: '+name)
        dest=extras/p.name; req(not dest.exists() and not dest.is_symlink(),'Native helper collision: '+name)
        if name=='fastconfig': raw=patch_fastconfig(raw)
        dest.write_bytes(raw); hashes[name]=sha(raw)
    beacon=BEACON/'beacon.py'
    req((HOST/'klippy/extras/beacon.py').resolve()==beacon.resolve(),'Beacon link mismatch')
    req(not (extras/'beacon.py').exists(),'Beacon collision'); shutil.copyfile(beacon,extras/'beacon.py')
    model=sources/'beacon_adaptive_heat_soak_model_training.csv'
    req(sha(model.read_bytes())=='f559357c8e3910cf37461b834100c4899b4be741691b324352fe99650b449506','Heat soak training data changed')
    shutil.copyfile(model,extras/model.name)
    # Keep the reviewed training data available; do not execute heat-soak commands.
    return target,hashes

def build_host_mcu(target,session):
    # Private, pinned Linux MCU binary avoids an upstream Klipper host MCU mismatch.
    config=subprocess.check_output(['git','-C',str(RATOS),'show',audit.CONFIGURATOR+':configuration/boards/rpi/firmware.config'])
    req(b'CONFIG_MACH_LINUX=y' in config,'Unexpected RPi firmware config')
    (target/'.config').write_bytes(config)
    with (session/'host-build.log').open('w') as log:
        for cmd in [['make','olddefconfig'],['make','-j2']]: subprocess.run(cmd,cwd=target,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=600)
    req('CONFIG_MACH_LINUX=y' in (target/'.config').read_text(),'Linux MCU build changed target')
    binary=target/'out/klipper.elf';req(binary.is_file() and binary.read_bytes()[:4]==b'\x7fELF','Missing host MCU executable')
    return binary

class Client:
    def __init__(self,path): self.path=str(path);self.id=0
    def call(self,method,params=None):
        req(method in {'info','objects/list','objects/query'},'Non-observation call refused');self.id+=1
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
            s.settimeout(4);s.connect(self.path);s.sendall(json.dumps({'id':self.id,'method':method,'params':params or {}}).encode()+b'\x03'); buf=b''
            while b'\x03' not in buf:
                x=s.recv(65536);req(x,'Socket closed');buf+=x;req(len(buf)<1048576,'API reply too large')
        result=json.loads(buf.split(b'\x03',1)[0]);req(result.get('id')==self.id and 'result' in result,'API error: '+str(result)[:300]);return result['result']

def stop(p):
    if p is not None and p.poll() is None:
        p.terminate()
        try:p.wait(timeout=10)
        except subprocess.TimeoutExpired:p.kill();p.wait()

def observe_cold_start(client, report):
    # The pinned native Heater initializes smoothed_temp to 0.0 before the
    # first ADC callback. Ready can precede that callback. Only an initial
    # zero is eligible for a short wait; never relax target/power or safety
    # checks, and never accept zero after a positive reading.
    heaters=('extruder','heater_bed')
    objects={name:['temperature','target','power'] for name in heaters}
    objects.update({'toolhead':['homed_axes'],
                    'mcu':['mcu_version','app'],
                    'mcu toolboard_t0':['mcu_version','app']})
    report['polls']=[]
    report['cold_observation']={'initial_sensor_timeout_seconds':10,
                                'required_good_polls':8,'good_polls':0,
                                'initial_pending_polls':0}
    summary=report['cold_observation']
    initialized=set()
    deadline=time.monotonic()+10
    while summary['good_polls']<8:
        req(client.call('info').get('state')=='ready',
            'Klippy left Ready during cold observation')
        rows=client.call('objects/query',{'objects':objects})['status']
        # Retain even the failing sample for diagnosis.
        report['polls'].append(rows)
        for name in heaters:
            r=rows[name]
            for field in ('target','power'):
                v=r[field]
                req(type(v) in (int,float) and math.isfinite(v) and v==0,
                    f'Nonzero or invalid heater {field}: {name}={v!r}')
        req(rows['toolhead']['homed_axes']=='',
            'Unexpected homed axes during startup')
        for name in ('mcu','mcu toolboard_t0'):
            req(rows[name]['app']=='Kalico' and 'gd13618c6' in rows[name]['mcu_version'],
                'Firmware mismatch: '+name)
        pending=[]
        for name in heaters:
            t=rows[name]['temperature']
            req(type(t) in (int,float) and math.isfinite(t) and 0<=t<60,
                f'Invalid or non-cold temperature: {name}={t!r} C')
            if t==0:
                req(name not in initialized,
                    f'Temperature returned to zero after initialization: {name}')
                pending.append(name)
            else:
                initialized.add(name)
        if pending:
            summary['initial_pending_polls']+=1
            req(time.monotonic()<deadline,
                'No positive cold temperature within 10 seconds: '+', '.join(pending))
        else:
            summary['good_polls']+=1
        time.sleep(1)
    req(client.call('info').get('state')=='ready',
        'Klippy left Ready after cold observation')


def full_start(session,target,binary,report):
    # No normal API socket, no Moonraker, no real print files, no G-code sent.
    # The physical MCUs WILL receive normal configuration commands. Outputs,
    # including motors, heaters and relay control, must be isolated.
    sock=session/'api.sock'; log=session/'klippy.log'; host=None;klip=None
    with (session/'host-mcu.log').open('w') as ho,(session/'process.log').open('w') as ko:
        try:
            host=subprocess.Popen([str(binary),'-I',str(session/'host-mcu'),'-m','0600'],stdout=ho,stderr=subprocess.STDOUT,cwd=session)
            for _ in range(50):
                if (session/'host-mcu').exists():break
                req(host.poll() is None,'Private host MCU exited');time.sleep(.2)
            req((session/'host-mcu').exists(),'Private host MCU not available')
            klip=subprocess.Popen([str(ENV),str(target/'klippy/klippy.py'),str(session/'printer.cfg'),'-a',str(sock),'--api-server-file-mode','0600','-I',str(session/'tty'),'-l',str(log)],cwd=session,stdout=ko,stderr=subprocess.STDOUT)
            client=Client(sock); end=time.monotonic()+80; state=None
            while time.monotonic()<end:
                if klip.poll() is not None:
                    # Native CRC mismatch may cause the deliberate host restart; allow one restart.
                    req(not report.get('crc_retry') and log.exists() and 'CRC mismatch' in log.read_text(errors='replace')[-16000:],'Full private Klippy exited; inspect log')
                    report['crc_retry']=True; time.sleep(3);sock.unlink(missing_ok=True)
                    klip=subprocess.Popen([str(ENV),str(target/'klippy/klippy.py'),str(session/'printer.cfg'),'-a',str(sock),'--api-server-file-mode','0600','-I',str(session/'tty'),'-l',str(log)],cwd=session,stdout=ko,stderr=subprocess.STDOUT)
                try: state=client.call('info')
                except (OSError,ValueError):time.sleep(.5);continue
                if state.get('state')=='ready':break
                if state.get('state') in ('error','shutdown'):raise ValueError(str(state.get('state_message'))[:800])
                time.sleep(.5)
            req(state and state.get('state')=='ready','Timed out waiting for full RatOS startup')
            all_objects=client.call('objects/list')['objects'];report['objects']=all_objects
            req({'mcu','mcu toolboard_t0','mcu rpi','extruder','heater_bed','toolhead','configfile'}<=set(all_objects),'Missing expected full printer objects')
            observe_cold_start(client, report)
            report['full_startup_passed']=True
        finally:stop(klip);stop(host)

def write_report(session,report):
    (session/'full-startup-audit.json').write_text(json.dumps(report,indent=2)+'\n')

def worker(session):
    req(os.getuid()!=0 and os.environ.get('RATOS_FULL_SANDBOX')=='1','Private sandbox worker only')
    session=Path(session).resolve(strict=True)
    req(session.parent==Path('/home/pi') and session.name.startswith('ratos-full-') and session.stat().st_uid==os.getuid(),'Invalid session')
    report=json.loads((session/'full-startup-audit.json').read_text())
    try: full_start(session,session/'kalico',session/'kalico/out/klipper.elf',report)
    except (Exception,KeyboardInterrupt) as e: report['error']=str(e);print('Stopped:',e,file=sys.stderr)
    finally: write_report(session,report)
    return 0 if report['full_startup_passed'] else 1

def sandbox_start(session,report):
    write_report(session,report);unit='ratos-full-test-'+session.name.removeprefix('ratos-full-')
    # Execute only a pi-owned private session in a time-bounded transient unit;
    # ordinary printer configs and the operating system stay read-only, no network.
    sandbox=['ProtectSystem=strict','ProtectHome=read-only','ReadWritePaths='+str(session),
             'PrivateTmp=yes','NoNewPrivileges=yes','RestrictSUIDSGID=yes','ProtectKernelTunables=yes',
             'ProtectKernelModules=yes','ProtectControlGroups=yes','IPAddressDeny=any',
             'RestrictAddressFamilies=AF_UNIX','DevicePolicy=closed','DeviceAllow=char-ttyACM rw',
             'InaccessiblePaths=-/run/dbus -/run/systemd/private','RuntimeMaxSec=160','KillMode=control-group']
    worker_copy=session/'qualify-worker.py';shutil.copyfile(Path(__file__),worker_copy)
    # Worker needs only the constants, not the native parser; copy the audit helper
    # and its JSON ref under the same scratch dir, rather than importing a repo outside it.
    shutil.copyfile(HERE.parents[1]/'phase7h/audit_candidate.py',session/'audit_candidate.py')
    shutil.copyfile(HERE.parents[1]/'phase7h/fan-reference.json',session/'fan-reference.json')
    cmd=['sudo','systemd-run','--unit='+unit,'--uid=pi','--wait','--collect','--pipe','--quiet','--setenv=RATOS_FULL_SANDBOX=1','--setenv=PYTHONDONTWRITEBYTECODE=1']
    cmd += ['--property='+v for v in sandbox]
    cmd += [str(ENV),str(worker_copy),'--worker',str(session)]
    try: subprocess.run(cmd,check=False)
    finally:
        subprocess.run(['sudo','systemctl','stop',unit],check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    updated=json.loads((session/'full-startup-audit.json').read_text());report.update(updated)
    req(report['full_startup_passed'],'Full startup not qualified; inspect the session report and logs')

def main():
    if len(sys.argv)==3 and sys.argv[1]=='--worker': return worker(sys.argv[2])
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('review',nargs='?');p.add_argument('--outputs-isolated',action='store_true',required=True);p.add_argument('--relay-isolated',action='store_true',required=True);p.add_argument('--stable-supply',action='store_true',required=True);p.add_argument('--prepare-only',action='store_true')
    a=p.parse_args();guard();path,bundle,contents,digest=snapshot(a.review)
    session=Path(tempfile.mkdtemp(prefix='ratos-full-',dir='/home/pi'));print('Full RatOS session:',session,flush=True)
    report={'stage':'full-ratos-startup-qualification','source':str(path),'source_sha256':digest,'full_startup_passed':False,'printer_config_activated':False,'operational':False,'physical_motion_tested':False,'heating_tested':False,'postprocessor_operation_tested':False}
    try:
        cfg,seen=audit.parse(RATOS,HOST,contents); result=audit.evaluate(cfg,seen,bundle['configuration']);report['reference_mismatches']=result['mismatches'];req(result['all_reference_checks_match'],'Hardware selection/pin review failed: '+str(result['mismatches'])[:600])
        (session/'gcodes').mkdir();(session/'ratos-variables.cfg').write_text(contents.get('ratos-variables.cfg','[Variables]\n'));(session/'printer.cfg').write_text(effective_config(cfg,session,report.setdefault('compatibility_changes',[]))); report['private_config_sha256']=sha((session/'printer.cfg').read_bytes())
        target,hashes=clone_runtime(session);report['runtime_sha256']=hashes
        # All runtime changes remain in the private checkout. No install to live extras.
        binary=build_host_mcu(target,session)
        if not a.prepare_only: sandbox_start(session,report)
    except (Exception,KeyboardInterrupt) as e: report.setdefault('error',str(e)); print('Stopped:',e,file=sys.stderr)
    finally: write_report(session,report);print('Report:',session/'full-startup-audit.json',flush=True)
    return 0 if report['full_startup_passed'] or (a.prepare_only and 'error' not in report) else 1
if __name__=='__main__':sys.exit(main())
