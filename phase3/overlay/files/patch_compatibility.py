#!/usr/bin/env python3
"""Port narrowly scoped RatOS configuration sources for the pinned Kalico.
Never install an extra, generate a live printer.cfg, or invoke printer commands.
"""
from pathlib import Path
import sys

HYBRID = "configuration/printers/v-core-3-hybrid/v-core-3-hybrid.cfg"
GUARD = "configuration/macros/util.cfg"
MESH = "configuration/klippy/ratos.py"
RESONANCE = "configuration/klippy/resonance_generator.py"
OLD_GUARD = """[gcode_macro VERIFY_HYBRID_INVERTED]
gcode:
	# inverted hybrid core-xy bugfix sanity check
	{% set inverted = False %}
	{% if printer.fastconfig.settings.ratos_hybrid_corexy is defined and printer.fastconfig.settings.ratos_hybrid_corexy.inverted is defined %}
		{% if printer.fastconfig.settings.ratos_hybrid_corexy.inverted|lower == 'true' %}
			{% set inverted = True %}
		{% endif %}
	{% endif %}
	{% if inverted == False %}
		{ action_emergency_stop("ratos_hybrid_corexy NOT INVERTED! Inverted hybrid core-xy bugfix not detected.") }
	{% endif %}"""
NEW_GUARD = """[gcode_macro VERIFY_HYBRID_INVERTED]
gcode:
	# Kalico native inverted hybrid CoreXY is required for V-Core 3.2H.
	{% set fast = printer.fastconfig|default({}) %}
	{% set settings = fast.settings|default({}) %}
	{% set motion = settings.printer|default({}) %}
	{% if motion.kinematics|default('')|lower != 'hybrid_corexy' or motion.invert_kinematics|default(false)|lower != 'true' %}
		{ action_emergency_stop("Kalico hybrid_corexy inversion not confirmed; refusing motion.") }
	{% endif %}"""

PATCHES = {
    HYBRID: [
        ("kinematics: ratos_hybrid_corexy", "kinematics: hybrid_corexy\ninvert_kinematics: true"),
        ("\n\n[ratos_hybrid_corexy]\ninverted: true", ""),
    ],
    GUARD: [(OLD_GUARD, NEW_GUARD)],
    MESH: [("BedMesh.ZMesh(org_mesh.get_mesh_params(), org_mesh.get_profile_name(), self.reactor)",
            "BedMesh.ZMesh(org_mesh.get_mesh_params(), org_mesh.get_profile_name())")],
    RESONANCE: [("from toolhead import ToolHead", "from klippy.toolhead import ToolHead")],
}

def patch(root):
    root = Path(root)
    pending = {}
    for rel, changes in PATCHES.items():
        path = root / rel
        original = path.read_text()
        result = original
        for before, after in changes:
            if result.count(before) != 1:
                raise RuntimeError(f"{rel}: expected exactly one original anchor: {before[:80]}")
            result = result.replace(before, after, 1)
        pending[path] = result
    # Validate all anchors before writing any file; fail closed on upstream drift.
    for path, result in pending.items():
        path.write_text(result)
        print(f"Patched candidate: {path.relative_to(root)}")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_compatibility.py CONFIGURATOR_CHECKOUT")
    patch(sys.argv[1])
