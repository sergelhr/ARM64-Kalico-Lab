#!/usr/bin/env python3
"""Open review export to the entire native RatOS printer catalogue."""
from pathlib import Path
import sys

WARNING = 'Only the Rat Rig V-Core 3.2H has been hardware tested with RatOS-Kalico. Other printer models are untested.'


def once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError("Unexpected patch anchor: " + old[:80])
    return source.replace(old, new, 1)


def patch(root):
    root = Path(root)
    router = root / "src/server/routers/printer.ts"
    s = router.read_text()
    start = s.index('\t\t\tconst size400 = c.size === 400')
    end = s.index('\t\t\tconst env = serverSchema.parse(process.env);', start)
    block = s[start:end]
    if 'Phase 7H export needs V-Core 3.2H 400' not in block or "c.controlboard !== 'btt-manta-m8p-20'" not in block:
        raise RuntimeError('Unexpected Phase 7H model guard')
    s = s[:start] + s[end:]
    # Native deserialization and generation still validate selections. Keep
    # the snapshot inert and restrict generated paths, not printer models.
    s = once(s, "const allowed = new Set(['RatOS.cfg', 'printer.cfg', 'ratos-variables.cfg',\n\t\t\t\t'sensorless-homing-x.cfg', 'sensorless-homing-y.cfg']);",
             r"const safeName = (name: string) => name.length <= 240 && /^(?:[A-Za-z0-9_][A-Za-z0-9_.-]*\/)*[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:cfg|conf)$/.test(name);")
    s = once(s, 'files.length > allowed.size', 'files.length > 64')
    s = once(s, '!allowed.has(f.fileName)', '!safeName(f.fileName)')
    s = once(s, 'f.content.length > 262144', 'f.content.length > 1048576')
    s = once(s, 'JSON.stringify(files).length > 1048576', 'JSON.stringify(files).length > 1900000')
    ui = root / "src/components/setup-steps/wizard-complete.tsx"
    t = once(ui.read_text(), "For the V-Core 3.2H 400 with Manta M8P v2 and one Orbitool O2s.", WARNING)
    router.write_text(s)
    ui.write_text(t)

if __name__ == "__main__":
    patch(sys.argv[1])
