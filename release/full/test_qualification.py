"""Pure pre-connect regression; optionally exercise the exact installed source."""
import copy
import os
from pathlib import Path
import unittest

import qualify


class FastConfig(unittest.TestCase):
    def test_preconnect_is_transient(self):
        # Minimal implementation of the guarded method with the same
        # contract; the image test below uses the real pinned RatOS module.
        raw=b'''import copy
class Helper:
    def get_status(self, eventtime=None):
        if not self._initialized:
            raise RuntimeError(f"{self.name}: get_status called before initialization!")
        return self
'''
        class Printer:
            def __init__(self):
                self.status={'config':{},'settings':{'extruder':{'x':1}},'warnings':[],
                             'save_config_pending':True,'save_config_pending_items':{'x':1}}
            def lookup_object(self,name): return self
            def get_reactor(self): return self
            def monotonic(self): return 1
            def get_status(self,eventtime): return self.status
        printer=Printer()
        ns={};exec(compile(qualify.patch_fastconfig(raw),'fastconfig.py','exec'),ns)
        obj=ns['Helper']();obj._printer=printer;obj._initialized=False
        first=obj.get_status();self.assertEqual(first['settings']['extruder']['x'],1)
        self.assertNotIn('save_config_pending',first);self.assertNotIn('save_config_pending_items',first)
        first['settings']['extruder']['x']=99
        self.assertEqual(printer.status['settings']['extruder']['x'],1)
        printer.status['settings']['extruder']['x']=2
        self.assertEqual(obj.get_status(2)['settings']['extruder']['x'],2)
        self.assertFalse(obj._initialized)
        obj._initialized=True;self.assertIs(obj.get_status(),obj)
        with self.assertRaises(ValueError):qualify.patch_fastconfig(b'pass\n')

    @unittest.skipUnless(os.environ.get('RATOS_FASTCONFIG_SOURCE'),'Exact RatOS source not available')
    def test_exact_pinned_fastconfig(self):
        from apply.worker import FASTCONFIG_FIXED
        raw=Path(os.environ['RATOS_FASTCONFIG_SOURCE']).read_bytes()
        self.assertEqual(qualify.sha(raw),qualify.UNGUARDED['fastconfig'])
        patched=qualify.patch_fastconfig(raw)
        self.assertEqual(qualify.sha(patched),FASTCONFIG_FIXED)
        ns={};exec(compile(patched,'fastconfig.py','exec'),ns)
        class Printer:
            def __init__(self): self.status={'config':{},'settings':{},'warnings':[], 'save_config_pending':True}
            def get_name(self): return 'fastconfig'
            def get_printer(self): return self
            def register_event_handler(self,*a): pass
            def lookup_object(self,*a): return self
            def get_reactor(self): return self
            def monotonic(self): return 1
            def get_status(self,*a): return self.status
        printer=Printer();obj=ns['load_config'](printer)
        self.assertEqual(obj.get_status(),{'config':{},'settings':{},'warnings':[]})
        self.assertFalse(obj._initialized)
        printer.status['settings']['extruder']={'pid_kp':28.4}
        obj._handle_connect()
        self.assertIs(obj.get_status(),obj)
        self.assertEqual(obj['settings']['extruder']['pid_kp'],28.4)
        self.assertIs(copy.deepcopy(obj),obj)


class BeaconMeshMetadata(unittest.TestCase):
    def test_only_known_profile_options_are_consumed_before_connect(self):
        src = "class BeaconMesh:\n\tdef __init__(self, config):\n\t\tself.config = config\n\t\tself._cotemporal_probing_helper = CotemporalProbingHelper(self.config)\n"
        seen=[]
        class Profile:
            def __init__(self,name): self.name=name
            def get(self,option,default): seen.append((self.name,option));return default
        class Config:
            def get_prefix_sections(self,prefix):
                self.assert_prefix=prefix
                return [Profile('bed_mesh default'),Profile('bed_mesh 60C')]
        ns={'CotemporalProbingHelper':lambda config:None}
        patched=qualify.patch_beacon_mesh_metadata(src)
        exec(compile(patched,'beacon_mesh.py','exec'),ns)
        c=Config();ns['BeaconMesh'](c)
        self.assertEqual(c.assert_prefix,'bed_mesh ')
        self.assertEqual({name for name,_ in seen},{'bed_mesh default','bed_mesh 60C'})
        self.assertEqual({key for _,key in seen},{'ratos_mesh_version','ratos_bed_temp','ratos_mesh_kind',
                         'ratos_beacon_probe_method','ratos_chamber_temp','ratos_proximity_mesh_bounds','ratos_notes'})
        self.assertEqual(len(seen),14)
        with self.assertRaises(ValueError):qualify.patch_beacon_mesh_metadata(patched)


if __name__=='__main__':unittest.main()
