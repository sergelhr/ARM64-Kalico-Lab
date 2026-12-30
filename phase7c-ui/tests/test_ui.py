import importlib.util
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location("patch_ui",Path(__file__).resolve().parents[1]/"patch_ui.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class PreviewUITests(unittest.TestCase):
    def test_hash_rejection_no_writes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for f in m.BEFORE:
                p=root/f
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text("changed")
            with self.assertRaises(RuntimeError):
                m.patch(root)
            self.assertTrue(all((root/f).read_text()=="changed" for f in m.BEFORE))
    def test_no_moonraker_database(self):
        self.assertIn("new DefaultValue()",m.LOCAL_SYNC)
        self.assertNotIn("useMoonraker(",m.LOCAL_SYNC)
        self.assertNotIn("saveItem(",m.LOCAL_SYNC)
    def test_no_websocket_url(self):
        result=m.moonraker("import { getHost } from '@/helpers/util';\nconst getWsURL = () => {\nreturn `ws://host/websocket`;\n};")
        self.assertIn("=> null",result)
        self.assertNotIn("ws://",result)
    def test_debug_zip_forbidden(self):
        self.assertIn("res.status(403)",m.debug_api("export const getDebugZipFiles = async () => {\n};\nexport default async function handler"))
        self.assertNotIn("createReadStream",m.debug_api("export const getDebugZipFiles = async () => {\n};\nexport default async function handler"))

if __name__=="__main__":
    unittest.main()
