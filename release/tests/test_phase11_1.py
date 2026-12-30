import ast
import importlib.util
import pathlib
import tempfile
import unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).resolve().parents[1]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
net=load('network_11_1','phase11_1/network.py')
lan=load('lan_11_1','lan/lan_identity.py')
ui=load('network_patch','phase11_1/patch.py')

class Network(unittest.TestCase):
    def test_nmcli_escape(self):
        self.assertEqual(net.fields(r'one\:two:90:WPA2'),['one:two','90','WPA2'])
        self.assertEqual(net.fields(r'foo\\bar:70:WPA3'),['foo\\bar','70','WPA3'])
        with patch.object(net,'run',return_value='net:20:WPA2\nnet:70:WPA2\nother:80:'):
            self.assertEqual(net.scan('wlan0'),[dict(ssid='other',signal=80,security=''),dict(ssid='net',signal=70,security='WPA2')])
    def test_ipv4_validation(self):
        self.assertEqual(net.ipv4_config({'method':'auto'}),{'method':'auto'})
        self.assertEqual(net.ipv4_config({'method':'manual','address':'192.168.1.123/24','gateway':'192.168.1.1','dns':'1.1.1.1'})['dns'],['1.1.1.1'])
        for a,g in [('8.8.8.8/24','8.8.8.1'),('192.168.1.123/0','192.168.1.1'),('192.168.1.123/24','192.168.2.1'),('192.168.1.0/24','192.168.1.1')]:
            with self.assertRaises(ValueError):net.ipv4_config(dict(method='manual',address=a,gateway=g))
    def test_wifi_security(self):
        self.assertEqual(net.wifi_config(dict(ssid='Home',password='12345678',security='WPA2'))[2],'wpa-psk')
        self.assertEqual(net.wifi_config(dict(ssid='Home',password='12345678',security='WPA3'))[2],'sae')
        for d in [dict(ssid='',security='WPA2',password='12345678'),dict(ssid='Home',security='WEP',password='12345678'),dict(ssid='Home',security='WPA2',password='123')]:
            with self.assertRaises(ValueError):net.wifi_config(d)
    def test_multi_lan(self):
        def iface(name,addr):
            return dict(ifname=name,flags=['UP'],addr_info=[dict(family='inet',scope='global',local=addr,prefixlen=24)])
        self.assertEqual(lan.select_all('ratos-kalico',[iface('eth0','192.168.1.123'),iface('wlan0','10.0.0.3'),iface('docker0','172.17.0.1')]),
                         ('ratos-kalico.local',[('10.0.0.3','10.0.0.0/24'),('192.168.1.123','192.168.1.0/24')]))
    def test_reject_arbitrary_actions(self):
        for action in ['shell','reboot','firmware_restart','wifi.join']:
            with self.assertRaises(ValueError):net.dispatch({'action':action})
    def test_ui_default_and_guard_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)/'src'
            for rel,src in [
                ('components/setup-steps/index.tsx','export const SetupSteps: React.FC<WizardProps> = (props) => {\nconst defaultStep = props.hasWifiInterface && !props.isConnectedToWifi ? 0 : 1;\n};'),
                ('components/setup-steps/wifi-setup.tsx','old'),
                ('app/wizard/page.tsx','const connected = true;\n<Wizard hasWifiInterface={false}/>'),
                ('server/trpc.ts','throw new Error("RatOS-Kalico preview: printer and system changes are disabled.");'),
                ('pages/api/dummy.ts','')]:
                p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(src)
            ui.patch(root.parent)
            self.assertIn('const defaultStep = 0;', (root/'components/setup-steps/index.tsx').read_text())
            self.assertIn('This operation is not implemented', (root/'server/trpc.ts').read_text())
            self.assertIn('createConnection', (root/'pages/api/ratos-network.ts').read_text())
    def test_crc_guard_retained(self):
        tree=ast.parse((ROOT/'full/qualify.py').read_text())
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='patch_phase11_restart')
        src=ast.get_source_segment((ROOT/'full/qualify.py').read_text(),node)
        self.assertIn('Failed automated reset of MCU',src)
        self.assertIn('handlers.insert(0, handlers.pop())',src)
        self.assertIn('expected_usb.issubset',src)
        self.assertIn('range(40)',src)

if __name__=='__main__':unittest.main()
