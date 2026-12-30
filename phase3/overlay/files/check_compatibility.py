#!/usr/bin/env python3
"""Host-only checks against actual pinned source. No G-code or device access."""
import ast
import configparser
import importlib.util
import json
import logging
import math
from pathlib import Path
import re
import sys
import textwrap
import types
from collections import namedtuple
import jinja2

from patch_compatibility import HYBRID, GUARD, MESH, RESONANCE

ENV = jinja2.Environment(
    "{%", "%}", "{", "}", extensions=["jinja2.ext.do", "jinja2.ext.loopcontrols"]
)

def cfg_read(path):
    cfg = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"), strict=False)
    cfg.read(path)
    return cfg

def gcode_blocks(path):
    section = None
    lines = path.read_text().splitlines()
    for i, line in enumerate(lines):
        if line.startswith("["):
            section = line
        if re.match(r"^gcode\s*:", line, re.I):
            block = [line.split(":", 1)[1].strip()]
            for following in lines[i + 1:]:
                if following.strip() and not following[0].isspace():
                    if following.startswith(("#", ";")):
                        continue
                    break
                block.append(following)
            yield section, i + 1, textwrap.dedent("\n".join(block))

class EmergencyStop(Exception):
    pass

def stop(message):
    raise EmergencyStop(message)

def test_guard(root):
    guard = next(code for section, _, code in gcode_blocks(root / GUARD)
                 if section == "[gcode_macro VERIFY_HYBRID_INVERTED]")
    template = ENV.from_string(guard)
    def render(printer):
        return template.render(printer=printer, action_emergency_stop=stop)
    def settings(**motion):
        return {"fastconfig": {"settings": {"printer": motion}}}
    render(settings(kinematics="hybrid_corexy", invert_kinematics=True))
    render(settings(kinematics="hybrid_corexy", invert_kinematics="true"))
    for bad in (settings(kinematics="hybrid_corexy", invert_kinematics=False),
                settings(kinematics="hybrid_corexy"), settings(kinematics="corexy", invert_kinematics=True),
                settings(kinematics="ratos_hybrid_corexy", invert_kinematics=True),
                {"fastconfig": {"settings": {"ratos_hybrid_corexy": {"inverted": True}}}}, {}):
        try:
            render(bad)
        except EmergencyStop:
            continue
        raise AssertionError(f"Hybrid inversion guard accepted invalid settings: {bad}")

def test_native_hybrid(path):
    # Load the *actual* Kalico class with fake host objects, never MCUs.
    class Stepper:
        def setup_itersolve(self, *args): self.mode = args
        def set_trapq(self, q): self.q = q
    class Rail:
        def __init__(self, name):
            self.name = name
            self.steppers = [Stepper() for _ in range(2 if name == "stepper_x" else 1)]
            self.linked = []
        def get_steppers(self): return self.steppers
        def get_endstops(self): return [(self, "y")]
        def add_stepper(self, s): self.linked.append(s)
        def setup_itersolve(self, *args): self.mode = args
        def get_range(self): return (0., 400.)
        def get_name(self): return self.name
        def set_position(self, pos): self.pos = pos
    class Config:
        def __init__(self, inverted): self.inverted = inverted
        def get_printer(self): return None
        def getsection(self, name): return name
        def getboolean(self, key, default):
            assert key == "invert_kinematics"
            return self.inverted
        def has_section(self, name): return False
        def getfloat(self, key, default, **kwargs):
            return {"max_z_velocity": 15., "max_z_accel": 20.}[key]
    class Head:
        Coord = namedtuple("Coord", "x y z e")
        def get_trapq(self): return None
        def get_max_velocity(self): return (300., 1500.)
    class Move:
        def __init__(self, end, delta):
            self.end_pos = end
            self.axes_d = delta
            self.move_d = math.sqrt(sum(x*x for x in delta))
        def move_error(self, reason="out of range"): return ValueError(reason)
        def limit_speed(self, *limits): self.speed = limits
    package = types.ModuleType("klippy")
    package.stepper = types.SimpleNamespace(LookupMultiRail=Rail)
    kin = types.ModuleType("klippy.kinematics")
    kin.idex_modes = types.SimpleNamespace()
    previous = {k: sys.modules.get(k) for k in ("klippy", "klippy.kinematics")}
    sys.modules["klippy"] = package
    sys.modules["klippy.kinematics"] = kin
    try:
        spec = importlib.util.spec_from_file_location("klippy.kinematics.hybrid_corexy", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        for key, value in previous.items():
            if value is None: sys.modules.pop(key, None)
            else: sys.modules[key] = value
    model = mod.load_kinematics(Head(), Config(True))
    x, y, z = model.rails
    assert [s.mode for s in x.steppers] == [
        ("corexy_stepper_alloc", b"+"), ("corexy_stepper_alloc", b"-")]
    assert y.linked == x.steppers
    assert y.mode == ("cartesian_stepper_alloc", b"y")
    assert model.calc_position({"stepper_x": 38., "stepper_y": 8., "stepper_z": 4.}) == [30., 8., 4.]
    assert mod.load_kinematics(Head(), Config(False)).calc_position(
        {"stepper_x": 38., "stepper_y": 8., "stepper_z": 4.}) == [46., 8., 4.]
    assert model.get_status(0)["homed_axes"] == ""
    def reject(move):
        try: model.check_move(move)
        except ValueError: return
        raise AssertionError("Unsafe mock move accepted")
    reject(Move([100., 100., 0.], [1., 1., 0.]))
    model.set_position([0., 0., 0., 0.], "xyz")
    assert model.get_status(0)["homed_axes"] == "xyz"
    model.check_move(Move([100., 100., 0.], [1., 1., 0.]))
    reject(Move([401., 100., 0.], [1., 1., 0.]))
    move = Move([100., 100., 1.], [0., 0., 1.])
    model.check_move(move)
    assert move.speed == (15., 20.)
    model.clear_homing_state("z")
    assert model.get_status(0)["homed_axes"] == "xy"
    reject(Move([100., 100., 1.], [0., 0., 1.]))

def test_zmesh(path):
    # Extract the pure numerical implementation, not hardware-dependent imports.
    parsed = ast.parse(path.read_text())
    names = {"ZMesh", "lerp", "constrain"}
    selected = [node for node in parsed.body if getattr(node, "name", "") in names]
    env = {"logging": logging, "math": math}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), env)
    params = {"min_x": 0., "max_x": 20., "min_y": 0., "max_y": 20.,
              "x_count": 3, "y_count": 3, "mesh_x_pps": 0, "mesh_y_pps": 0,
              "algo": "direct", "tension": 0.2}
    matrix = [[0., .1, .2], [.1, .2, .3], [.2, .3, .4]]
    original = env["ZMesh"](params, "phase3")
    original.build_mesh(matrix)
    # Same constructor call and copy sequence used by the adapted RatOS code.
    copy = env["ZMesh"](original.get_mesh_params(), original.get_profile_name())
    copy.build_mesh(original.get_probed_matrix())
    assert math.isclose(copy.calc_z(10., 10.), .2)
    copy.set_zero_reference(10., 10.)
    assert math.isclose(copy.calc_z(10., 10.), 0., abs_tol=1e-8)
    assert math.isclose(original.calc_z(10., 10.), .2)

def check(root, kalico):
    cfg = cfg_read(root / HYBRID)
    assert cfg.get("printer", "kinematics") == "hybrid_corexy"
    assert cfg.getboolean("printer", "invert_kinematics")
    assert not cfg.has_section("ratos_hybrid_corexy")
    assert cfg.getfloat("printer", "max_velocity") == 300.
    assert cfg.getfloat("printer", "max_accel") == 1500.
    assert cfg.getfloat("heater_bed", "min_temp") == 0.
    assert cfg.getfloat("heater_bed", "max_temp") == 140.
    assert cfg_read(root / "configuration/printers/voron-v24/voron-v24.cfg").get("printer", "kinematics") == "corexy"
    test_guard(root)
    test_native_hybrid(kalico / "klippy/kinematics/hybrid_corexy.py")
    test_zmesh(kalico / "klippy/extras/bed_mesh.py")
    assert "BedMesh.ZMesh(org_mesh.get_mesh_params(), org_mesh.get_profile_name())" in (root / MESH).read_text()
    assert "from klippy.toolhead import ToolHead" in (root / RESONANCE).read_text()
    for rel in (MESH, RESONANCE):
        ast.parse((root / rel).read_text())
    # Syntax audit only, not a claim that every macro's runtime API is compatible.
    conf = root / "configuration"
    paths = [conf / p for p in ("macros.cfg", "homing.cfg", "shell-macros.cfg", "printers/base.cfg")]
    paths += sorted((conf / "macros").glob("*.cfg"))
    paths += sorted((conf / "printers/voron-v24").glob("*macros*.cfg"))
    paths += sorted((conf / "printers/v-core-3-hybrid").glob("*macros*.cfg"))
    count = 0
    issues = []
    for path in paths:
        for section, line, code in gcode_blocks(path):
            count += 1
            try: ENV.parse(code)
            except jinja2.TemplateSyntaxError as exc:
                issues.append({"file": str(path.relative_to(root)), "section": section, "line": line + (exc.lineno or 1) - 1, "error": str(exc)})
    assert count > 0
    report = {
        "stage": "phase3-compatibility-preview",
        "hardware_tested": False, "operational": False,
        "hybrid_native_mock_checks": "passed",
        "inversion_guard_template_checks": "passed",
        "zmesh_numeric_checks": "passed",
        "macro_templates_parsed": count, "macro_syntax_issues": issues,
        "candidate_only": ["ratos.py", "resonance_generator.py", "fastconfig.py", "named_offsets.py"],
        "blocked": ["ratos_homing.py", "beacon_mesh.py", "RatOS CLI postprocess",
                    "firmware updates", "MCU flashing", "configuration writes"],
    }
    print(json.dumps(report, indent=2))
    if issues:
        raise RuntimeError("Macro syntax audit found unresolved issues")
    return report

if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit("usage: check_compatibility.py CONFIGURATOR_CHECKOUT KALICO_CHECKOUT [REPORT]")
    report = check(Path(sys.argv[1]), Path(sys.argv[2]))
    if len(sys.argv) == 4:
        Path(sys.argv[3]).write_text(json.dumps(report, indent=2) + "\n")
