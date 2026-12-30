#!/usr/bin/env python3
"""Narrow candidate-only fixes. Refuse upstream drift without partial writes."""
import sys
from pathlib import Path

PATCHES = {
    "configuration/printers/base.cfg": [
        ("enable_force_move: True", "enable_force_move: False"),
        ("allow_unknown_gcode_generator: True", "allow_unknown_gcode_generator: False"),
    ],
    "configuration/klippy/named_offsets.py": [
        ("def _handle_motor_off(self, print_time):", "def _handle_motor_off(self):"),
    ],
}
def patch(root):
    pending = {}
    for rel, changes in PATCHES.items():
        path = Path(root) / rel
        result = path.read_text()
        for old, new in changes:
            if result.count(old) != 1:
                raise RuntimeError(f"Unexpected upstream anchor in {rel}: {old}")
            result = result.replace(old, new, 1)
        pending[path] = result
    for path, result in pending.items():
        path.write_text(result)
        print(f"Phase 4 candidate patched: {path}")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_phase4.py CONFIGURATOR_CHECKOUT")
    patch(sys.argv[1])
