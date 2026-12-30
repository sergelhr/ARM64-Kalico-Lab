import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import worker as w
import broker as b

class Apply(unittest.TestCase):
    def fixture(self):
        return {'schema':'ratos-kalico-phase7h-review-v1','host_commit':w.PIN,'configurator_commit':w.RATOS_PIN,
                'operational':False,'printer_config_activated':False,'configuration':{'printer':'v-core-3-hybrid'},
                'files':[{'fileName':'RatOS.cfg','content':'data'},{'fileName':'printer.cfg','content':'[include RatOS.cfg]'}]}
    def test_digest_timestamp_ignored(self):
        d=self.fixture();a=w.canonical(d);d['exported_at']='later';d['files'].reverse()
        self.assertEqual(a,w.canonical(d))
        d['files'][0]['content']='other';self.assertNotEqual(a,w.canonical(d))
    def test_wrong_schema(self):
        d=self.fixture();d['host_commit']='other'
        with self.assertRaises(ValueError):w.canonical(d)
    def test_approval_scope(self):
        self.assertEqual(b.validate({'snapshot':'2026-12-24T16-45-47-679Z-1oXSXM','isolated':True}),'2026-12-24T16-45-47-679Z-1oXSXM')
        for d in ({'snapshot':'../../etc','isolated':True},{'snapshot':'2026-12-24T16-45-47-679Z-1oXSXM','isolated':False},{'snapshot':'2026-12-24T16-45-47-679Z-1oXSXM','isolated':True,'command':'x'}):
            with self.assertRaises(ValueError):b.validate(d)
    def rows(self):
        return {'extruder':{'temperature':18.65,'target':0,'power':0},'heater_bed':{'temperature':16.81,'target':0,'power':0},
                'toolhead':{'homed_axes':''},'mcu':{'app':'Kalico','mcu_version':'v2026.12.00-1-gd13618c6'},
                'mcu toolboard_t0':{'app':'Kalico','mcu_version':'v2026.12.00-1-gd13618c6'}}
    def test_cold_guards(self):
        w.validate_rows(self.rows())
        for field,value in [('temperature',60),('temperature',float('nan')),('temperature',0),('target',1),('power',.1)]:
            r=self.rows();r['extruder'][field]=value
            with self.assertRaises(ValueError):w.validate_rows(r)
        r=self.rows();r['toolhead']['homed_axes']='z'
        with self.assertRaises(ValueError):w.validate_rows(r)
    def test_exact_paths(self):
        p=Path('/home/pi/ratos-full-x2tk6tfy')
        raw=(f'serial={p}/host-mcu\npath={p}/gcodes\nfilename={p}/ratos-variables.cfg\n').encode()
        out=w.live_config(raw,p);self.assertNotIn(str(p).encode(),out)
        self.assertIn(b'/run/ratos-kalico-host/mcu',out)
        with self.assertRaises(ValueError):w.live_config(raw+b'other='+str(p).encode(),p)
    def test_split_preserves_qualified_values_and_user_ownership(self):
        flat=b'''[mcu]
serial: /dev/example
[extruder]
heater_pin: PB9
sensor_type: PT1000
max_temp: 350
rotation_distance: 4.69
control: pid
pid_kp: 28.413
pid_ki: 1.334
pid_kd: 151.300
[heater_bed]
heater_pin: PB1
control: pid
pid_kp: 22.2
pid_ki: 1.08
pid_kd: 114
[gcode_macro RatOS]
variable_test: True
gcode:
    RESPOND MSG="test"
[stepper_z]
position_endstop: 0.1
step_pin: PG9
[input_shaper]
shaper_freq_x: 39
[beacon model default]
model_offset: 0.02
'''
        original='[include RatOS.cfg]\n[extruder]\nrotation_distance: 4.5\n[gcode_macro RatOS]\nvariable_test: False\n'
        a,b=w.split_live_config(flat,original)
        generated=w.raw_parser(a.decode());personal=w.raw_parser(b.decode());effective=w.raw_parser(flat.decode())
        self.assertEqual(personal['extruder']['rotation_distance'],'4.69') # qualified, not unreviewed wizard value
        self.assertEqual(personal['gcode_macro RatOS']['variable_test'],'True')
        self.assertEqual(generated['extruder']['heater_pin'],'PB9')
        self.assertEqual(generated['extruder']['max_temp'],'350')
        self.assertFalse(generated.has_option('extruder','pid_kp'))
        self.assertFalse(generated.has_option('extruder','control'))
        self.assertFalse(generated.has_option('heater_bed','pid_kd'))
        self.assertFalse(generated.has_section('beacon model default'))
        self.assertEqual(personal['input_shaper']['shaper_freq_x'],'39')
        self.assertEqual(personal['stepper_z']['position_endstop'],'0.1')
        for sec in effective.sections():
            self.assertTrue(generated.has_section(sec) or personal.has_section(sec))
            for key,val in effective.items(sec,raw=True):
                g=generated.has_option(sec,key);p=personal.has_option(sec,key)
                self.assertNotEqual(g,p,(sec,key))
                self.assertEqual((generated if g else personal).get(sec,key,raw=True),val)
    def test_flattened_include_refused(self):
        with self.assertRaises(ValueError):w.split_live_config(b'[include other.cfg]\n','[include RatOS.cfg]\n')
    def test_backup_rollback(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);live=p/'live';live.mkdir();cfg=p/'config';cfg.mkdir()
            approved=live/'approved';approved.mkdir()
            for f in w.FILES:(approved/f).write_text('new '+f)
            (cfg/'printer.cfg').write_text('old printer')
            (cfg/'RatOS.cfg').symlink_to('prior.cfg')
            with patch.object(w,'LIVE',live),patch.object(w,'CONFIG',cfg),patch.object(w,'verify_approved',return_value={'bundle_digest':'x'}):
                w.stage('id')
                self.assertEqual((cfg/'printer.cfg').read_text(),'new printer.cfg')
                w.rollback()
                self.assertEqual((cfg/'printer.cfg').read_text(),'old printer')
                self.assertEqual((cfg/'RatOS.cfg').readlink(),Path('prior.cfg'))
                self.assertFalse((cfg/'ratos-variables.cfg').exists())
                self.assertFalse((live/'installed.json').exists())
    def test_broker_order(self):
        calls=[]
        data={'snapshot':'2026-12-24T16-45-47-679Z-1oXSXM','isolated':True}
        fd=__import__('os').open('/dev/null',0)
        def sys(*a):
            calls.append(a)
            if a[0]=='show':return 'inactive'
        def work(*a):
            calls.append(a)
            if a[0]=='verify':raise ValueError('bad temperature')
        # Proc check only sees a process whose argv ends specifically with
        # klippy/klippy.py, not this unit test.
        with patch.object(b,'acquire_lock',return_value=fd),patch.object(b,'system',side_effect=sys),patch.object(b,'worker',side_effect=work):
            with self.assertRaisesRegex(ValueError,'bad temperature'):b.activate(data)
        self.assertIn(('stop',b.UNIT,b.HOST),calls)
        self.assertLess(calls.index(('stop',b.UNIT,b.HOST)),calls.index(('rollback',)))
        self.assertNotIn(('commit',),calls)
    def test_active_refusal(self):
        fd=__import__('os').open('/dev/null',0)
        data={'snapshot':'2026-12-24T16-45-47-679Z-1oXSXM','isolated':True}
        with patch.object(b,'acquire_lock',return_value=fd),patch.object(b,'system',return_value='active'),patch.object(b,'worker') as work:
            with self.assertRaises(ValueError):b.activate(data)
            work.assert_not_called()
    def test_worker_direct_uid(self):
        cmd=b.worker_command(('stage','2026-12-24T16-45-47-679Z-1oXSXM'),'test-worker')
        self.assertEqual(cmd[0],'/usr/bin/systemd-run')
        self.assertIn('--uid=pi',cmd)
        self.assertIn('--gid=pi',cmd)
        self.assertIn('--property=NoNewPrivileges=yes',cmd)
        self.assertIn('--property=PrivateDevices=yes',cmd)
        self.assertEqual(cmd[-2:],[ 'stage','2026-12-24T16-45-47-679Z-1oXSXM'])
        for args in (('stage','../../etc'),('root',),('verify','other')):
            with self.assertRaises(ValueError):b.worker_command(args,'test-worker')
    def test_worker_error_message(self):
        import subprocess
        r=subprocess.CompletedProcess([],1,'','ValueError: Wrong selected configuration\nFinished with result: exit-code')
        with patch.object(b.subprocess,'run',return_value=r):
            with self.assertRaisesRegex(RuntimeError,'Wrong selected configuration'):b.worker('verify')
    def test_patch_anchors(self):
        spec=importlib.util.spec_from_file_location('patch_apply',Path(__file__).parent/'patch.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        fixtures=[
            "import { saveCandidate } from '@/server/helpers/ratos-kalico-save';\nconfig: SerializedPrinterConfiguration, persist: z.boolean().optional()\nreturn { ...bundle, saved_path: input.persist === true ? saveCandidate(bundle) : null };",
            """const downloadReview = async (persist = false) => {
JSON.stringify({ config: serializedPrinterConfiguration, persist })
controller.abort(), 30000
setReviewMessage('Configuration saved on Pi: ' + bundle.saved_path + ' (not activated)');
'Export timed out after 30 seconds. Retry or check the Configurator log.'
{reviewLoading ? 'Working…' : 'Save configuration on Pi'}
                                </button>
Save creates a persistent candidate snapshot. The running printer configuration is not changed.""",
            "Save or download candidate configuration files; no printer activation",
            "RatOS-Kalico commissioning: save configurations without applying them; RatOS catalogue firmware updates. No automatic printer activation."
        ]
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            for rel,source in zip(mod.PATHS,fixtures):
                f=p/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(source)
            (p/mod.HELPER).parent.mkdir(parents=True)
            mod.patch(p)
            self.assertIn('Save & Apply',(p/mod.PATHS[1]).read_text())
            self.assertIn('await applyCandidate(saved_path)',(p/mod.PATHS[0]).read_text())

if __name__=='__main__':unittest.main()
