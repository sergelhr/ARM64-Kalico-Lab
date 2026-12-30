import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
profile=load('printer_identity',ROOT/'identity/profile.py')
lan=load('lan_identity',ROOT/'lan/lan_identity.py')

def iface(ip,prefix=24):
    return {'flags':['UP'],'addr_info':[{'family':'inet','scope':'global','local':ip,'prefixlen':prefix}]}

class Identity(unittest.TestCase):
    def test_profiles(self):
        for key,host,name in [('vcore','ratos-kalico','V-Core 3.2H 400'),('voron','ratos-voron','Voron 2.4 350')]:
            with tempfile.TemporaryDirectory() as root:
                root=Path(root); etc=root/'etc'; etc.mkdir(); (etc/'cloud/cloud.cfg.d').mkdir(parents=True)
                (etc/'hostname').write_text('mainsailos\n')
                (etc/'hosts').write_text('127.0.0.1 localhost\n127.0.1.1 mainsailos\n::1 localhost\n')
                theme=root/'theme'
                profile.install(key,root,theme)
                self.assertEqual((etc/'hostname').read_text(),host+'\n')
                self.assertEqual((etc/'hosts').read_text(),f'127.0.0.1 localhost\n127.0.1.1\t{host}\n::1 localhost\n')
                self.assertEqual(json.loads((theme/'default.json').read_text()),{'general':{'printername':name},'editor':{'klipperRestartMethod':'RESTART'}})
                self.assertEqual((etc/'cloud/cloud.cfg.d/99-ratos-kalico-identity.cfg').read_text(),'preserve_hostname: true\n')
                with self.assertRaises(ValueError): profile.install(key,root,theme)
    def test_hosts(self):
        self.assertEqual(profile.hosts_text('127.0.0.1 localhost\n','ratos-voron'),'127.0.0.1 localhost\n127.0.1.1\tratos-voron\n')
        with self.assertRaises(ValueError): profile.hosts_text('','bad_host')
    def test_lan_selection(self):
        self.assertEqual(lan.select('ratos-kalico',[iface('192.168.1.123')]),('192.168.1.123','192.168.1.0/24','ratos-kalico.local'))
        self.assertEqual(lan.select('ratos-voron',[iface('192.168.1.123'),iface('10.0.0.7')],'10.0.0.7'),('10.0.0.7','10.0.0.0/24','ratos-voron.local'))
    def test_reject_unsafe_subnets(self):
        for interface in ([],[iface('192.168.1.123',0)],[iface('8.8.8.8')],[iface('192.168.1.123'),iface('10.0.0.7')]):
            with self.assertRaises(ValueError): lan.select('ratos-kalico',interface)
        with self.assertRaises(ValueError): lan.select('ratos-kalico',[iface('192.168.1.123')],'192.168.1.50')
        with self.assertRaises(ValueError): lan.select('bad_host',[iface('192.168.1.123')])
    def test_welcome_and_lan_guards(self):
        s=(ROOT/'overlay/82-identity').read_text()
        self.assertIn('configuration/Logo-white.png',s)
        self.assertIn('/home/pi/printer_data/config/RatOS',s)
        self.assertNotIn('printer.cfg"',s)
        s=(ROOT/'lan/install.sh').read_text()
        for guard in ['auth_basic off;','deny all','ratos_lan_bad_host','ratos_lan_cross_site','ratos_lan_bad_origin','"POST|http://$mdns" 0']:
            self.assertIn(guard,s)
