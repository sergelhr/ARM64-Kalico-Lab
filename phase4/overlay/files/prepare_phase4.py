#!/usr/bin/env python3
"""Install test-only source files without exposing an upstream operational CLI."""
from pathlib import Path
import shutil
import sys

def prepare(root, assets):
    root, assets = Path(root), Path(assets)
    targets = [
        (assets / "phase4-review.test.ts", root / "src/__tests__/phase4-review.test.ts"),
        (assets / "phase4-postprocess.ts", root / "src/cli/phase4-postprocess.ts"),
    ]
    script = root / "src/cli/build.ts"
    old = "ratos: 'ratos.tsx',"
    if script.read_text().count(old) != 1 or any(dest.exists() for _, dest in targets):
        raise RuntimeError("Unexpected CLI build entry point or pre-existing Phase 4 sources")
    for src, dest in targets:
        shutil.copyfile(src, dest)
    script.write_text(script.read_text().replace(old, "'ratos-postprocess-preview': 'phase4-postprocess.ts',", 1))

if __name__ == "__main__":
    prepare(*sys.argv[1:])
