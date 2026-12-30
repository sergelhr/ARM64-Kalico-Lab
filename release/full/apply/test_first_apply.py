import os
import shutil
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import first_apply as f
import broker as b

NAME='2026-12-26T08-03-52-142Z-9wqNDc'
SESSION='/home/pi/ratos-full-ny58mtxv'


class FirstApply(unittest.TestCase):
    def test_scoped_commands(self):
        for action,value in [('prepare',NAME),('cold',SESSION),('prepare-live',SESSION),('native',None)]:
            cmd,timeout=f.command(action,value,'test-unit')
            self.assertIn('--uid=pi',cmd)
            self.assertIn('--gid=pi',cmd)
            self.assertIn('--property=NoNewPrivileges=yes',cmd)
            self.assertIn('--property=IPAddressDeny=any',cmd)
            self.assertLess(timeout,200)
            self.assertNotIn('sudo',cmd)
            if action=='cold':
                self.assertIn('--property=DevicePolicy=closed',cmd)
                self.assertIn('--property=DeviceAllow=char-ttyACM rw',cmd)
                self.assertIn('--property=ReadWritePaths='+SESSION,cmd)
            elif action=='prepare':
                self.assertIn('--property=DevicePolicy=closed',cmd)
                self.assertNotIn('--property=PrivateDevices=yes',cmd)
                self.assertFalse(any(x.startswith('--property=DeviceAllow=') for x in cmd))
                self.assertIn('--property=ReadWritePaths=/home/pi',cmd)
            else:
                self.assertIn('--property=PrivateDevices=yes',cmd)
        for action,value in [('prepare','../../etc/passwd'),('cold','/tmp/x'),('prepare-live',SESSION+'/etc'),('native','anything'),('shell','x')]:
            with self.assertRaises(ValueError):f.command(action,value,'test-unit')

    def test_first_order_and_failure(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); conf=p/'lan.conf'
            conf.write_text('# RatOS-Kalico LAN direct HTTP v1\n')
            def run(action,value):
                if action=='prepare':return 'Full RatOS session: '+SESSION+'\n'
                return ''
            with patch.object(f,'LAN',conf),patch.object(f,'LIVE',p/'live'),patch.object(f,'CONFIG',p/'cfg'),patch.object(f,'APPROVAL',p/'approval'),patch.object(b,'system',return_value='active'),patch.object(f,'run_pi',side_effect=run) as worker,patch.object(f,'copy_approval') as approve:
                f.qualify_first(NAME)
                self.assertEqual([x.args[0] for x in worker.call_args_list],['prepare','cold','prepare-live','native'])
                approve.assert_called_once_with(Path(SESSION))
                worker.reset_mock();approve.reset_mock()
                def fail(action,value):
                    if action=='cold':raise ValueError('bad sensor')
                    return run(action,value)
                worker.side_effect=fail
                with self.assertRaisesRegex(RuntimeError,'bad sensor'):f.qualify_first(NAME)
                self.assertEqual([x.args[0] for x in worker.call_args_list],['prepare','cold'])
                approve.assert_not_called()
                cfg=p/'cfg';cfg.mkdir();(cfg/'printer.cfg').touch()
                worker.reset_mock()
                with self.assertRaisesRegex(ValueError,'Existing printer configuration'):f.qualify_first(NAME)
                worker.assert_not_called()

    def test_broker_order_refuses_failed_qualification(self):
        fd=os.open('/dev/null',0)
        data={'snapshot':NAME,'isolated':True}
        with patch.object(b,'acquire_lock',return_value=fd),patch.object(b,'system',return_value='inactive') as system,patch.object(b,'worker') as worker:
            with self.assertRaisesRegex(ValueError,'cold failed'):
                b.activate(data,prepare_first=lambda n:(_ for _ in ()).throw(ValueError('cold failed')))
            worker.assert_not_called()
            self.assertFalse(any(c.args[0]=='start' for c in system.call_args_list))
    def test_manta_pd14_patch(self):
        release=Path(f.__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);orig=p/'original';orig.mkdir();(p/'patched').mkdir()
            for name in ('compile-firmware.sh','firmware-check.py','o2s-broker.py'):
                shutil.copyfile(release/'controls'/name,orig/name)
            (orig/'flash.tsx').write_text('<p>Compiles the pinned Kalico source using the selected RatOS board profile. No hardware connection is needed.</p>')
            subprocess.run([sys.executable,str(release/'relay/patch_pd14.py'),str(p)],check=True)
            out=p/'patched'
            self.assertIn('CONFIG_INITIAL_PINS="PD14"',(out/'compile-firmware.sh').read_text())
            self.assertIn('PD14" if board=="btt-manta-m8p-20" else ""',(out/'firmware-check.py').read_text())
            self.assertIn('PD14" if board == "btt-manta-m8p-20" else ""',(out/'o2s-broker.py').read_text())
            self.assertIn("Manta startup profile: PD14",(out/'flash.tsx').read_text())
            for name in ('firmware-check.py','o2s-broker.py'):
                compile((out/name).read_text(),name,'exec')
            subprocess.run(['bash','-n',str(out/'compile-firmware.sh')],check=True)

    def test_install_image_never_starts_klipper(self):
        shell=(Path(f.__file__).parent/'install-image.sh').read_text()
        self.assertIn('systemctl --root=/ disable klipper.service',shell)
        self.assertIn('systemctl --root=/ enable ratos-kalico-apply.socket',shell)
        self.assertNotIn('systemctl start',shell)
        self.assertNotIn('enable --now',shell)

if __name__=='__main__':unittest.main()
