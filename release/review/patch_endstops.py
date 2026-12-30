#!/usr/bin/env python3
"""Refresh only the endstop display on the final RatOS review page."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REL = 'src/components/setup-steps/wizard-complete.tsx'
HELPER = 'src/data/ratos-kalico-review-endstops.ts'


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError('Unexpected review anchor: ' + old[:100])
    return source.replace(old, new, 1)


def rewrite(source):
    source = once(source, "import { xEndstopOptions } from '@/data/endstops';",
                  "import { xEndstopOptions } from '@/data/endstops';\n"
                  "import { resolveReviewEndstops } from '@/data/ratos-kalico-review-endstops';")
    source = once(source, 'interface ConfirmToolheadProps {\n\ttoolOrAxis: ToolOrAxis;',
                  'interface ConfirmToolheadProps {\n\ttoolOrAxis: ToolOrAxis;\n'
                  "\tprinterConfig: PrinterConfiguration;\n"
                  "\tselectedToolhead: PrinterConfiguration['toolheads'][number];")
    source = once(source, 'const { toolhead, setToolhead } = useToolheadConfiguration(props.toolOrAxis);',
                  'const { toolhead, setToolhead } = useToolheadConfiguration(props.toolOrAxis);\n'
                  '\tconst reviewEndstops = resolveReviewEndstops(props.printerConfig, props.selectedToolhead);')
    for axis in ('x', 'y'):
        source = once(source, f'{{toolhead.getConfig().{axis}Endstop?.title ?? \'None selected\'}}',
                      f'{{reviewEndstops.{axis}?.title ?? \'Selected endstop unavailable\'}}')
        source = once(source, f'{{toolhead.getConfig().{axis}Endstop?.badge?.map((b) => (',
                      f'{{reviewEndstops.{axis}?.badge?.map((b) => (')
    source = once(source, '<ConfirmToolhead key={tool.axis} toolOrAxis={tool.axis} />',
                  '''<ConfirmToolhead
											key={tool.axis}
											toolOrAxis={tool.axis}
											printerConfig={parsedPrinterConfiguration.data}
											selectedToolhead={tool}
										/>''')
    return source


def patch(root):
    root = Path(root)
    target = root / REL
    helper = root / HELPER
    if not target.is_file() or target.is_symlink() or helper.exists() or helper.is_symlink():
        raise ValueError('Unexpected Configurator review source')
    result = rewrite(target.read_text())
    content = (HERE / 'review-endstops.ts').read_text()
    helper.write_text(content)
    target.write_text(result)


if __name__ == '__main__':
    patch(sys.argv[1])
