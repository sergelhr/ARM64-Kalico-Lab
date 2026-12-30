#!/usr/bin/env python3
"""Parse both actual generated configurations with Kalico's own parser.
All generated data is synthetic; this does not instantiate any printer,
MCU, heater, endstop, macro or real kinematics object.
"""
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from types import SimpleNamespace, ModuleType
from collections import namedtuple
import ast
import copy
import importlib.util
import json
import math
import sys

def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

def check_extensions(repo, kalico):
    # Confirm the real pinned event dispatch: Kalico sends no print_time.
    tree = ast.parse((kalico / "klippy/extras/stepper_enable.py").read_text())
    events = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
              and isinstance(node.func, ast.Attribute) and node.func.attr == "send_event"
              and node.args and isinstance(node.args[0], ast.Constant)
              and node.args[0].value == "stepper_enable:motor_off"]
    assert len(events) == 1 and len(events[0].args) == 1 and not events[0].keywords
    source = repo / "configuration/klippy"
    fast = load_module("ratos_preview_fastconfig", source / "fastconfig.py")
    offsets = load_module("ratos_preview_named_offsets", source / "named_offsets.py")

    class GCode:
        Coord = namedtuple("Coord", "x y z e")
        def __init__(self):
            self.handlers = {key: lambda *a: None for key in ("SAVE_GCODE_STATE", "RESTORE_GCODE_STATE", "GET_POSITION")}
            self.base_gcode_handlers = {"GET_POSITION": self.handlers["GET_POSITION"]}
        def register_command(self, name, func, when_not_ready=False, desc=None):
            if func is None:
                self.base_gcode_handlers.pop(name, None)
                return self.handlers.pop(name, None)
            self.handlers[name] = func
            if when_not_ready:
                self.base_gcode_handlers[name] = func
        def get_command_help(self): return {}
        def error(self, msg): return ValueError(msg)
    class MockTransform:
        def __init__(self): self.position = [10., 20., 30., 0.]; self.moves = []
        def get_position(self): return self.position
        def move(self, pos, speed): self.moves.append((pos, speed))
    class Move:
        def __init__(self):
            self.next = MockTransform()
            self.resets = 0
        def set_move_transform(self, transform, force=False):
            assert force
            self.transform = transform
            return self.next
        def reset_last_position(self): self.resets += 1
    class Printer:
        def __init__(self):
            self.events = {}
            self.move = Move()
            self.gcode = GCode()
            self.status = {"settings": {"printer": {"kinematics": "hybrid_corexy", "invert_kinematics": True}},
                           "config": {}, "warnings": [], "save_config_pending": False, "save_config_pending_items": {}}
            self.objects = {"gcode": self.gcode, "gcode_move": self.move,
                            "ratos": SimpleNamespace(debug_echo=lambda *_: None),
                            "configfile": SimpleNamespace(get_status=lambda _: self.status)}
        def register_event_handler(self, event, cb): self.events.setdefault(event, []).append(cb)
        def lookup_object(self, name): return self.objects[name]
        def get_reactor(self): return SimpleNamespace(monotonic=lambda: 0.)
        def config_error(self, msg): return ValueError(msg)
        def send(self, event):
            for cb in self.events.get(event, []): cb()
    printer = Printer()
    config = SimpleNamespace(get_name=lambda: "preview", get_printer=lambda: printer)
    cached = fast.load_config(config)
    try: cached.get_status()
    except RuntimeError: pass
    else: raise AssertionError("fastconfig returned status before connect")
    named = offsets.load_config(config)
    printer.send("klippy:connect")
    assert cached.get_status()["settings"]["printer"]["invert_kinematics"] is True
    printer.status["settings"]["printer"]["invert_kinematics"] = False
    assert cached.get_status()["settings"]["printer"]["invert_kinematics"] is True
    assert "save_config_pending" not in cached
    assert copy.deepcopy(cached) is cached
    named.set("hotend_thermal_expansion", z=.25)
    named.set("user_probe_z_offset", z=.1)
    assert math.isclose(named.get_status()["combined_offset"].z, .35)
    assert math.isclose(named.get_position()[2], 29.65)
    named.move([10., 20., 30., 0.], 5.)
    assert math.isclose(printer.move.next.moves[-1][0][2], 30.35)
    count = len(printer.move.next.moves)
    printer.send("stepper_enable:motor_off") # The actual Kalico event has no arguments.
    assert math.isclose(named.get_status()["combined_offset"].z, .1)
    assert len(printer.move.next.moves) == count  # Reset must not schedule motion.
    assert printer.move.resets >= 3
    return {"fastconfig_snapshot": "mock lifecycle passed", "named_offsets_motor_off": "mock lifecycle passed"}

def parse_candidate(repo, kalico, entry):
    # Only import the parser, not the printer process. All I/O is restricted
    # to the isolated generated files and the pinned Configurator templates.
    # Bypass klippy/__init__.py, which initializes the firmware package and
    # pulls in reactor/serial dependencies. The parser and its pure-Python
    # sibling dependencies are still loaded verbatim from the pinned tree.
    for name, directory in (("klippy", kalico / "klippy"),
                            ("klippy.extras", kalico / "klippy/extras")):
        if name not in sys.modules:
            package = ModuleType(name)
            package.__path__ = [str(directory)]
            sys.modules[name] = package
    from klippy.configfile import PrinterConfig
    templates = (repo / "configuration").resolve()
    seen = set()
    with TemporaryDirectory(prefix="ratos-phase4-review-") as tmp:
        stage = Path(tmp).resolve()
        names = set()
        for f in entry["files"]:
            name = PurePosixPath(f["fileName"])
            assert not name.is_absolute() and ".." not in name.parts and name.parts
            assert name.parts[0] != "RatOS" and str(name) not in names
            names.add(str(name))
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f["content"])
        (stage / "RatOS").symlink_to(templates, target_is_directory=True)
        assert {"RatOS.cfg", "printer.cfg"} <= names
        class ReviewParser(PrinterConfig):
            def _read_config_file(self, filename):
                resolved = Path(filename).resolve()
                if not (resolved.is_relative_to(stage) or resolved.is_relative_to(templates)):
                    raise RuntimeError(f"Include outside isolated review tree: {resolved}")
                seen.add(str(resolved.relative_to(templates)) if resolved.is_relative_to(templates)
                         else str(resolved.relative_to(stage)))
                return super()._read_config_file(filename)
        dummy = SimpleNamespace(lookup_object=lambda name: SimpleNamespace(ready_gcode_handlers={"SAVE_CONFIG": None}))
        parser = ReviewParser(dummy)
        top = stage / "printer.cfg"
        cfg = parser._build_config_wrapper(parser._read_config_file(top), str(top)).fileconfig
        label = entry["label"]
        hybrid = label == "v-core-3-hybrid-400"
        assert label in ("v-core-3-hybrid-400", "voron-v24-350")
        assert cfg.get("printer", "kinematics") == ("hybrid_corexy" if hybrid else "corexy")
        if hybrid:
            assert cfg.getboolean("printer", "invert_kinematics")
            assert cfg.has_section("z_tilt") and not cfg.has_section("quad_gantry_level")
            assert cfg.has_section("stepper_x1") and cfg.has_section("stepper_y1")
            assert not cfg.has_section("stepper_z3")
            assert cfg.get("gcode_macro RatOS", "variable_home_y_first").lower() == "true"
            assert "printers/v-core-3-hybrid/400.cfg" in seen
        else:
            assert cfg.has_section("quad_gantry_level") and not cfg.has_section("z_tilt")
            assert cfg.has_section("stepper_z3")
            assert "printers/voron-v24/350.cfg" in seen
        for axis in ("x", "y", "z"):
            assert cfg.has_section("stepper_" + axis)
            assert cfg.getfloat("stepper_" + axis, "position_max") > 0
        assert cfg.has_section("probe") and not cfg.has_section("beacon")
        assert not cfg.has_section("ratos_hybrid_corexy")
        assert not cfg.getboolean("force_move", "enable_force_move")
        assert not cfg.getboolean("ratos", "allow_unknown_gcode_generator")
        assert cfg.getfloat("heater_bed", "min_temp") == 0.
        assert cfg.getfloat("heater_bed", "max_temp") == (140. if hybrid else 120.)
        assert cfg.getfloat("extruder", "min_extrude_temp") > 0
        mcus = {}
        for sec in cfg.sections():
            if sec == "mcu" or sec.startswith("mcu "):
                assert not cfg.has_option(sec, "canbus_uuid"), "No CAN in synthetic target fixtures"
                mcus[sec] = cfg.get(sec, "serial", fallback=None)
        assert mcus and all(mcus.values())
        # Report non-native section prefixes without loading or importing extras.
        extras = []
        for name in sorted({s.split()[0] for s in cfg.sections()}):
            # Stepper and extruder sections are consumed by native kinematics,
            # not by a Python module whose name equals the section prefix.
            if name.startswith("stepper_") or name == "extruder" or (name.startswith("extruder") and name[8:].isdigit()):
                continue
            if not (kalico / "klippy/extras" / (name + ".py")).exists() and not (kalico / "klippy" / (name + ".py")).exists():
                extras.append(name)
        return {"label": label, "kinematics": cfg.get("printer", "kinematics"),
                "invert_kinematics": cfg.getboolean("printer", "invert_kinematics", fallback=False),
                "include_files": sorted(seen), "section_count": len(cfg.sections()),
                "generated_files": sorted(names), "non_native_section_prefixes": extras,
                "serial_examples_not_verified": mcus,
                "force_move_enabled": False, "allow_unknown_gcode_generator": False,
                "validated": "native parser / structural checks only"}

def check(repo, kalico, out):
    payload = json.loads((out / "generated-configs.json").read_text())
    assert payload["synthetic"] is True and payload["operational"] is False
    entries = payload["results"]
    assert {e["label"] for e in entries} == {"voron-v24-350", "v-core-3-hybrid-400"}
    result = {"stage": "phase4-generated-configuration-review",
              "synthetic": True, "hardware_tested": False, "operational": False,
              "profiles": [parse_candidate(repo, kalico, e) for e in entries],
              "extensions": check_extensions(repo, kalico),
              "blocked": ["actual board wiring and serial IDs", "ratos_homing safety redesign",
                          "runtime macro and RatOS extra qualification", "Beacon / CAN",
                          "live config save, firmware flash, heater and motor activation"]}
    (out / "configuration-audit.json").write_text(json.dumps(result, indent=2) + "\n")
    for p in result["profiles"]:
        print(f"{p['label']}: parsed {p['section_count']} sections, {len(p['include_files'])} files; non-native sections: {p['non_native_section_prefixes']}")
    print(result["extensions"])
if __name__ == "__main__":
    check(*(Path(x).resolve() for x in sys.argv[1:]))
