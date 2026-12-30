#!/usr/bin/env python3
"""Repair the download hook of the size-format hotfix, without patching server code."""
import hashlib
from pathlib import Path
import sys
from patch_export import direct_download

BEFORE = "78a61f84163276e47c0a46f8e01664cb990096ab147e4b6690b0b9d99fa2c88c"
REL = "src/components/setup-steps/wizard-complete.tsx"

def patch(root):
    p = Path(root) / REL
    if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest() != BEFORE:
        raise RuntimeError("Unexpected installed Phase 7H review source; no changes written")
    updated = direct_download(p.read_text())
    p.write_text(updated)

if __name__ == "__main__":
    patch(sys.argv[1])
