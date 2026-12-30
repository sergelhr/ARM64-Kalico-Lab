#!/usr/bin/env python3
"""Repair the original installed Phase 7H router and review badges."""
import hashlib
from pathlib import Path
import sys
from patch_export import replace, review_board_reports, direct_download

OLD = """			if (c.printer !== 'v-core-3-hybrid' || c.size !== 400 ||
				c.controlboard !== 'btt-manta-m8p-20' || c.toolheads.length !== 1 ||
				c.toolheads[0].toolboard !== 'ldo-orbitool-o2s') {
				throw new Error('Phase 7H export supports V-Core 3.2H 400, Manta M8P v2 and one Orbitool O2s.');
			}"""
NEW = """			const size400 = c.size === 400 || c.size === '400' ||
				(typeof c.size === 'object' && c.size !== null &&
					c.size.x === 400 && c.size.y === 400 && c.size.z === 400);
			if (c.printer !== 'v-core-3-hybrid' || !size400 ||
				c.controlboard !== 'btt-manta-m8p-20' || c.toolheads.length !== 1 ||
				c.toolheads[0].toolboard !== 'ldo-orbitool-o2s') {
				throw new Error('Phase 7H export needs V-Core 3.2H 400, Manta M8P v2 and one Orbitool O2s. Received: ' +
					JSON.stringify({ printer: c.printer, size: c.size, controlboard: c.controlboard,
						toolboards: c.toolheads.map((t) => t.toolboard) }));
			}"""
BEFORE = "8cda2e8f35bed34a128ee97af0db0c29a7b729a245a8be36eb9fa708ba18c95d"

WIZARD_BEFORE = "b51600040e2807d537b1a4ee19ba0a885b77e2b4a4595f1268078a438fdeb425"

def patch(root):
    root = Path(root)
    router = root / "src/server/routers/printer.ts"
    wizard = root / "src/components/setup-steps/wizard-complete.tsx"
    for p, sha in ((router, BEFORE), (wizard, WIZARD_BEFORE)):
        if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            raise RuntimeError(f"Unexpected original Phase 7H source: {p}; no changes written")
    pending = {router: replace(router.read_text(), OLD, NEW),
               wizard: direct_download(review_board_reports(wizard.read_text()))}
    for p, source in pending.items():
        p.write_text(source)

if __name__ == "__main__":
    patch(sys.argv[1])
