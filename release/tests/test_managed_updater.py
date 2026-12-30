"""No hardware, server startup, network or filesystem mutation by the updater."""
import ast
import asyncio
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('managed_patch',ROOT/'update-manager/patch.py')
patch=importlib.util.module_from_spec(spec);spec.loader.exec_module(patch)


class FakeBase:
    def __init__(self,config): self.server=config.server;self.saved=0
    def _save_state(self): self.saved+=1
    async def rollback(self): raise self.server.error('Rollback unavailable')


def instance(info,connected=True):
    ns={'BaseDeploy':FakeBase,'pathlib':__import__('pathlib')}
    exec(compile(patch.MANAGED,'managed_updater.py','exec'),ns)
    conn=SimpleNamespace(klippy_info=info,is_connected=lambda:connected)
    return ns['ImageManagedKalico'](SimpleNamespace(server=SimpleNamespace(error=RuntimeError)),conn)


class ManagedUpdater(unittest.TestCase):
    def setUp(self):
        self.info={'app':'Kalico','klipper_path':'/home/pi/ratos-kalico-live/runtime',
                   'software_version':'v2026.12.00-1-gd13618c6-dirty'}

    def test_actual_version_and_pinned_display(self):
        status=instance(self.info).get_update_status()
        self.assertEqual(status['version'],self.info['software_version'])
        self.assertEqual(status['remote_version'],status['version'])
        self.assertEqual(status['info_tags'],['desc=Kalico (image-managed / pinned)'])
        self.assertEqual(status['configured_type'],'zip')
        self.assertTrue(status['is_valid'])
        self.assertEqual(status['warnings'],[])
        self.assertNotIn('detached',status)
        self.assertNotIn('recovery_url',status)

    def test_no_stale_or_invented_status(self):
        self.assertEqual(instance(self.info,False).get_update_status(),{})
        self.assertEqual(instance({}).get_update_status(),{})
        for change in ({'app':'Klipper'},{'klipper_path':'/tmp/other'}, {'software_version':'v1.0.0'}):
            status=instance(dict(self.info,**change)).get_update_status()
            self.assertFalse(status['is_valid'])
            self.assertEqual(status['remote_version'],'?')
            self.assertTrue(status['warnings'])

    def test_no_update_or_rollback(self):
        updater=instance(self.info)
        with self.assertRaisesRegex(RuntimeError,'image-managed'): asyncio.run(updater.update())
        with self.assertRaises(RuntimeError): asyncio.run(updater.rollback())
        asyncio.run(updater.refresh())
        self.assertEqual(updater.saved,1)

    def test_wrong_source_rejected(self):
        with self.assertRaisesRegex(ValueError,'pinned blob'):patch.transform(b'pass\n')

    @unittest.skipUnless(os.environ.get('MOONRAKER_UPDATER_SOURCE'),'Pinned Moonraker source available during image validation')
    def test_exact_pinned_source(self):
        transformed=patch.transform(Path(os.environ['MOONRAKER_UPDATER_SOURCE']).read_bytes())
        tree=ast.parse(transformed)
        classes={x.name:x for x in tree.body if isinstance(x,ast.ClassDef)}
        methods={x.name:x for x in classes['UpdateManager'].body if isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef))}
        self.assertIn("self.updaters['klipper'] = ImageManagedKalico(kcfg, self.kconn)",ast.get_source_segment(transformed,methods['__init__']))
        self.assertNotIn('AppType.detect',ast.get_source_segment(transformed,methods['_set_klipper_repo']))
        full=ast.get_source_segment(transformed,methods['_handle_full_update_request'])
        self.assertIn("if name in ['klipper', 'moonraker', 'system']:",full)
        self.assertIn('if isinstance(kupdater, AppDeploy):',full)
        recover=ast.get_source_segment(transformed,methods['_handle_repo_recovery'])
        self.assertIn('not isinstance(updater, GitDeploy)',recover)

if __name__=='__main__':unittest.main()
