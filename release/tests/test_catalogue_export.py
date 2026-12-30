"""Catalogue expansion regression; no actual Next build or hardware access."""
import importlib.util
import pathlib
import subprocess
import tempfile
import unittest
import shutil

ROOT=pathlib.Path(__file__).resolve().parents[2]
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
export=module('old_export',ROOT/'phase7h/patch_export.py')
expand=module('open_export',ROOT/'release/overlay/files/extend_export.py')

class CatalogueExport(unittest.TestCase):
    def test_native_generator_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            router=root/'src/server/routers/printer.ts';ui=root/'src/components/setup-steps/wizard-complete.tsx'
            for p in (router,ui):p.parent.mkdir(parents=True)
            router.write_text(export.API);ui.write_text(export.BUTTON)
            expand.patch(root)
            s=router.read_text()
            self.assertNotIn('size400',s);self.assertNotIn('c.printer !==',s);self.assertNotIn('c.controlboard !==',s)
            self.assertIn('deserializePrinterConfiguration(c)',s)
            self.assertIn('Expected inactive preview configuration',s)
            self.assertIn('!safeName(f.fileName)',s)
            self.assertIn(expand.WARNING,ui.read_text())
    @unittest.skipUnless(shutil.which('node'),'Node not installed')
    def test_path_rules(self):
        # Execute the actual JS regex from the save helper and generated router.
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);router=root/'src/server/routers/printer.ts';ui=root/'src/components/setup-steps/wizard-complete.tsx'
            for p in (router,ui):p.parent.mkdir(parents=True)
            router.write_text(export.API);ui.write_text(export.BUTTON);expand.patch(root)
            snippets=[]
            for src in (router.read_text(),(ROOT/'release/controls/save-candidate.ts').read_text()):
                line=next(l.strip() for l in src.splitlines() if 'const safeName =' in l)
                snippets.append(line.replace('name: string','name'))
            self.assertEqual(snippets[0],snippets[1])
            subprocess.run(['node','-e',snippets[0]+'''
                for (const n of ['printer.cfg','crowsnest.conf','vaoc/adjust-y-max.cfg']) if(!safeName(n)) throw Error(n);
                for (const n of ['../foo.cfg','/foo.cfg','x/../../foo.cfg','x\\\\foo.cfg','.hidden.cfg','review.json','x.sh']) if(safeName(n)) throw Error(n);
            '''],check=True)

if __name__=='__main__':unittest.main()
