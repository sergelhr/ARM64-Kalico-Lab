#!/usr/bin/env python3
"""Add review-only hardware choices and the O2S-specific TMC2240 rref."""
from pathlib import Path
import sys

DRIVER = "src/server/helpers/klipper-config.ts"
ANCHOR = """			if (preset) {
				const { driver, voltage, ...rest } = preset;"""
REPLACEMENT = """			// Orbitool O2S has a 12k reference resistor. Kalico requires rref.
			if (rail.driver.type === 'TMC2240' && utils.isExtruderToolheadAxis(rail.axis)
				&& utils.getToolhead(rail.axis).getToolboard()?.id === 'ldo-orbitool-o2s') {
				section.push('rref: 12000');
			}
""" + ANCHOR

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError(f"Unexpected upstream anchor: {old}")
    return text.replace(old, new, 1)

def patch(root):
    root = Path(root)
    driver = root / DRIVER
    changed = replace_once(driver.read_text(), ANCHOR, REPLACEMENT)
    extruder = root / "configuration/extruders/orbiter-2-5.cfg"
    hotend = root / "configuration/hotends/rapido-2-uhf-pt1000.cfg"
    if extruder.exists() or hotend.exists():
        raise RuntimeError("Phase 5 hardware definitions already exist")
    e = (extruder.parent / "orbiter-2.cfg").read_text()
    e = replace_once(e, '"title": "Orbiter 2"', '"title": "Orbiter 2.5 (review)"')
    e = replace_once(e, "rotation_distance: 4.63", "rotation_distance: 4.69")
    h = (hotend.parent / "rapido-plus-uhf.cfg").read_text()
    h = replace_once(h, '"title": "Phaetus Rapido Plus UHF"', '"title": "Phaetus Rapido 2 UHF PT1000 (review)"')
    warning = "# Phase 5 review only: inherited defaults are not commissioned or safe to activate.\n"
    driver.write_text(changed)
    extruder.write_text(warning + e)
    hotend.write_text(warning + h)

if __name__ == "__main__":
    patch(sys.argv[1])
