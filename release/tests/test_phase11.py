import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location('check_update', Path(__file__).resolve().parents[1] / 'phase11/check-update.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
PIN = 'd13618c659f49b1a9235c80a5b16fc4cc6967952'
OTHER = 'a' * 40


class Phase11(unittest.TestCase):
    def test_exact_pin(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'manifest'
            p.write_text('RELEASE_CHANNEL=private-preview\nKALICO_COMMIT=' + PIN + '\n')
            self.assertEqual(m.image_pin(p), PIN)
            for bad in ('', 'KALICO_COMMIT=main\n', 'KALICO_COMMIT=' + PIN + '\nKALICO_COMMIT=' + OTHER):
                p.write_text(bad)
                with self.assertRaises(ValueError):
                    m.image_pin(p)

    def test_exact_remote_ref(self):
        run = Mock(return_value=subprocess.CompletedProcess([], 0, PIN+'\trefs/heads/main\n', ''))
        self.assertEqual(m.upstream_head(run), PIN)
        run.assert_called_once_with(['git','ls-remote','--exit-code',m.UPSTREAM,m.REF],
                                    capture_output=True,text=True,timeout=30,check=True,cwd='/')

    def test_reject_unexpected_remote_result(self):
        for bad in ('', PIN+'\trefs/heads/other\n', 'bad\trefs/heads/main\n',
                    PIN+'\trefs/heads/main\n'+OTHER+'\trefs/heads/main\n'):
            with self.assertRaises(ValueError):
                m.upstream_head(Mock(return_value=subprocess.CompletedProcess([],0,bad,'')))

    def test_no_update_even_if_different(self):
        for head, expected in ((PIN,'matches'),(OTHER,'different-candidate-needs-review')):
            r=m.report(PIN,head)
            self.assertEqual(r['status'],expected)
            self.assertFalse(r['update_applied'])
            self.assertFalse(r['runtime_verified'])
            self.assertFalse(r['ancestry_verified'])
            self.assertTrue(r['requires_qualified_release'])

    def test_network_failure(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            m.upstream_head(Mock(side_effect=subprocess.TimeoutExpired('git',30)))
