#!/usr/bin/env python3
"""Apply previously device-validated Phase 7C UI fixes before first Next build."""
import sys
from pathlib import Path
from patch_configurator_base import apply
from patch_ui import patch as ui1
from patch_firmware_preview import patch as ui2
if len(sys.argv)!=2:
    raise SystemExit("usage: patch_configurator.py CONFIGURATOR_CHECKOUT")
root=Path(sys.argv[1])
apply(root)
ui1(root)
ui2(root)
print("Phase 7D: both CM5-validated Configurator UI fixes included")
