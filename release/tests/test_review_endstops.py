import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('review_patch', ROOT / 'review/patch_endstops.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

SOURCE = """import { xEndstopOptions } from '@/data/endstops';
interface ConfirmToolheadProps {
	toolOrAxis: ToolOrAxis;
}
const { toolhead, setToolhead } = useToolheadConfiguration(props.toolOrAxis);
{toolhead.getConfig().xEndstop?.title ?? 'None selected'}
{toolhead.getConfig().xEndstop?.badge?.map((b) => (
{toolhead.getConfig().yEndstop?.title ?? 'None selected'}
{toolhead.getConfig().yEndstop?.badge?.map((b) => (
<ConfirmToolhead key={tool.axis} toolOrAxis={tool.axis} />
serializePrinterConfiguration(parsedPrinterConfiguration.data)
"""

class Review(unittest.TestCase):
    def test_patch_uses_exact_final_selection(self):
        new = p.rewrite(SOURCE)
        self.assertIn('resolveReviewEndstops(props.printerConfig, props.selectedToolhead)', new)
        self.assertIn('printerConfig={parsedPrinterConfiguration.data}', new)
        self.assertIn('selectedToolhead={tool}', new)
        for axis in ('x', 'y'):
            self.assertIn(f'reviewEndstops.{axis}?.badge', new)
            self.assertNotIn(f'toolhead.getConfig().{axis}Endstop?.badge', new)
        self.assertIn('serializePrinterConfiguration(parsedPrinterConfiguration.data)', new)
        self.assertIn('Selected endstop unavailable', new)

    def test_reject_changed_source_without_partial_write(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            f = root / p.REL
            f.parent.mkdir(parents=True)
            helper = root / p.HELPER
            helper.parent.mkdir(parents=True)
            broken = SOURCE.replace('xEndstop?.badge', 'obsoleteEndstop?.badge')
            f.write_text(broken)
            with self.assertRaises(ValueError):
                p.patch(root)
            self.assertEqual(f.read_text(), broken)
            self.assertFalse(helper.exists())
            f.write_text(SOURCE)
            p.patch(root)
            self.assertEqual(f.read_text(), p.rewrite(SOURCE))
            self.assertEqual(helper.read_text(), (p.HERE / 'review-endstops.ts').read_text())

    def test_image_runs_real_typescript_regression(self):
        overlay = (ROOT / 'overlay/81-native-xy').read_text()
        self.assertIn('pnpm exec tsx "$app/data/ratos-kalico-review-endstops.test.ts"', overlay)
        self.assertLess(overlay.index('pnpm exec tsx'), overlay.index('pnpm build'))
