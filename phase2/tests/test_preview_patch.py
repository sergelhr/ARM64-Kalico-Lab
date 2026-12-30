import importlib.util
import pathlib
import tempfile
import unittest

MODULE = pathlib.Path(__file__).resolve().parents[1] / "overlay/files/patch_configurator.py"
spec = importlib.util.spec_from_file_location("patch_configurator", MODULE)
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)

FIXTURE = {
    "src/server/trpc.ts": "import { initTRPC } from '@trpc/server';\nexport const publicProcedure = t.procedure;\n",
    "src/instrumentation.ts": "symlinkKlippyExtensions()\nsymlinkMoonrakerExtensions()\nregenerateKlipperConfiguration()\n",
    "src/server/routers/index.ts": "import { statSync } from 'fs';\n\tosVersion: publicProcedure.query(async () => {\nreturn '/etc/ratos-release';\n}),\n\tipAddress: publicProcedure.query(() => {}),\n",
    "src/next.config.mjs": "experimental: {\n},\n",
    "src/app/wizard/page.tsx": "import React, { use } from 'react';\nimport { isConnectedToWifi } from '@/server/helpers/wpa-cli';\nimport { getWirelessInterface } from '@/server/helpers/iw';\nconst connected = use(isConnectedToWifi());\n\tconst wifiInterface = use(getWirelessInterface());\n<NoSSR><Wizard hasWifiInterface={wifiInterface != null && wifiInterface.trim() != ''} /></NoSSR>\n",
    "src/app/fonts.tsx": "import { Inter } from 'next/font/google';\nconst variable = '--inter-font';\n",
    "src/styles/globals.css": "body {}\n",
}

class PreviewPatchTests(unittest.TestCase):
    def make_files(self, root):
        for file, content in FIXTURE.items():
            path = root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)

    def test_patch_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.make_files(root)
            patch.apply(root)
            trpc = (root / "src/server/trpc.ts").read_text()
            self.assertIn("previewQueries.has(path)", trpc)
            self.assertIn("previewMutations.has(path)", trpc)
            self.assertIn("FORBIDDEN", trpc)
            self.assertIn("return next()", trpc)
            self.assertNotIn("symlinkKlippyExtensions()", (root / "src/instrumentation.ts").read_text())
            self.assertIn("MainsailOS 3.0.2", (root / "src/server/routers/index.ts").read_text())
            with self.assertRaises(ValueError):
                patch.apply(root)

    def test_missing_anchor_leaves_source_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.make_files(root)
            (root / "src/next.config.mjs").write_text("changed")
            with self.assertRaises(ValueError):
                patch.apply(root)
            self.assertEqual((root / "src/server/trpc.ts").read_text(), FIXTURE["src/server/trpc.ts"])

    def test_font_fallback_retains_chart_style(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self.make_files(root)
            patch.apply(root)
            font = (root / "src/app/fonts.tsx").read_text()
            self.assertIn("variable:", font)
            self.assertIn("className:", font)
            self.assertIn("style: { fontFamily: 'system-ui, sans-serif' }", font)
            self.assertNotIn("next/font/google", font)

    def test_no_operational_procedures(self):
        blocked = {"kill", "reboot", "printer.saveConfiguration", "printer.regenerateConfiguration",
                   "mcu.compile", "mcu.flashAllConnected", "mcu.flashViaPath", "mcu.dfuFlash",
                   "printer.flashBeacon", "wifi.join", "wifi.hostname", "klippy-extensions.symlink",
                   "moonraker-extensions.symlink"}
        self.assertTrue(blocked.isdisjoint(patch.READ_ONLY))
        self.assertTrue(blocked.isdisjoint(patch.PREVIEW_MUTATIONS))
        self.assertIn("printer.printers", patch.READ_ONLY)
        self.assertIn("printer.getFilesToWrite", patch.PREVIEW_MUTATIONS)

if __name__ == "__main__":
    unittest.main()
