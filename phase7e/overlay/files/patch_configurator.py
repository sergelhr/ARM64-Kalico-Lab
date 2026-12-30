#!/usr/bin/env python3
"""Build original preview with UI1, UI2 and the new read-only firmware report."""
import sys
from pathlib import Path
from patch_configurator_base import apply
from patch_ui import patch as ui1
from patch_firmware_preview import patch as ui2
from patch_firmware_review import patch as review
root=Path(sys.argv[1])
apply(root)
ui1(root)
ui2(root)
review(root)
print("Phase 7E firmware report UI included")
