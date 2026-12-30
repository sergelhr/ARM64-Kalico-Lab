#!/usr/bin/env python3
"""Exercise real Kalico dispatcher, move transform and Jinja status on fake hardware.

This is a software-only harness. It never imports/constructs a physical printer
or a real MCU, toolhead, heater, endstop or probe instance.
"""
import argparse
import configparser
import hashlib
import json
import math
from pathlib import Path
import tempfile
from types import SimpleNamespace
import copy

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def inspect_cli(path):
    # This is deliberately an offline protocol adapter, NOT a print-start hook.
    outcomes = []
    terminal = False
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        require(isinstance(row, dict) and not terminal, "Unexpected postprocessor record")
        kind = row.get("result")
        require(kind in {"progress", "waiting", "success"}, "Postprocessor error, warning or unknown record")
        if kind == "success":
            outcomes.append(row.get("payload"))
            terminal = True
    require(len(outcomes) == 1 and isinstance(outcomes[0], dict), "Missing terminal success")
    data = outcomes[0]
    require(data.get("printability") == "READY" and data.get("isProcessed") is False
            and data.get("processedForIdex") is False, "Not a non-IDEX read-only inspection")
    require(isinstance(data.get("generator"), str) and data["generator"]
            and data["generator"] != "unknown" and isinstance(data.get("generatorVersion"), str)
            and data["generatorVersion"], "Missing slicer identification")
    analysis = data.get("analysisResult")
    require(isinstance(analysis, dict) and bool(analysis), "Missing analysis result")
    coords = {}
    for key in ("firstMoveX", "firstMoveY"):
        if key in analysis:
            raw = analysis[key]
            require(not isinstance(raw, bool) and isinstance(raw, (str, int, float)),
                    f"Invalid {key}")
            value = float(raw)
            require(math.isfinite(value), f"Nonfinite {key}")
            coords[key] = value
    return {"protocol": "offline NDJSON validated", "print_start": False,
            "generator": data["generator"], "generator_version": data["generatorVersion"],
            "first_move": coords, "input_transformed": False}

class Mutex:
    def __init__(self):
        self.locked = False
    def test(self):
        return self.locked
    def __enter__(self):
        require(not self.locked, "Unexpected re-entrant mutex acquisition")
        self.locked = True
    def __exit__(self, *_):
        self.locked = False

class FakeToolhead:
    def __init__(self):
        self.position = [10., 20., 30., 0.]
        self.moves = []
    def get_position(self):
        return list(self.position)
    def move(self, pos, speed):
        self.moves.append((list(pos), speed))
        self.position = list(pos)

class FakePrinter:
    def __init__(self, error):
        self.events = {}
        self.objects = {}
        self.shutdowns = []
        self.command_error = error
        lock = Mutex()
        self.reactor = SimpleNamespace(mutex=lambda: lock, monotonic=lambda: 0.)
    def get_start_args(self):
        return {}
    def is_shutdown(self):
        return bool(self.shutdowns)
    def get_reactor(self):
        return self.reactor
    def register_event_handler(self, event, cb):
        self.events.setdefault(event, []).append(cb)
    def send_event(self, event, *args):
        for cb in self.events.get(event, []):
            cb(*args)
    def lookup_object(self, name, *default):
        if name in self.objects:
            return self.objects[name]
        if default:
            return default[0]
        raise self.config_error("Missing object: " + name)
    def lookup_objects(self, prefix=None):
        return [(name, obj) for name, obj in self.objects.items()
                if prefix is None or name.split()[0] == prefix]
    def config_error(self, msg):
        return ValueError(msg)
    def invoke_shutdown(self, msg):
        self.shutdowns.append(msg)

class FakeConfig:
    def __init__(self, printer, name):
        self.printer, self.name = printer, name
    def get_printer(self):
        return self.printer
    def get_name(self):
        return self.name
    def getboolean(self, name, default):
        return default
    def has_section(self, name):
        return False

def expect_error(error, action, label):
    try:
        action()
    except error:
        return
    raise RuntimeError("Expected rejection: " + label)

def qualified_lifecycle(repo, kalico):
    from klippy import compat
    compat.install()
    from klippy.gcode import GCodeDispatch
    from klippy.extras.gcode_move import GCodeMove
    from klippy.extras.gcode_macro import PrinterGCodeMacro
    from klippy.extras import ratos, named_offsets, fastconfig
    source = repo / "configuration/klippy"
    for module in (ratos, named_offsets, fastconfig):
        name = module.__name__.split(".")[-1]
        require(Path(module.__file__).resolve() == (source / (name + ".py")).resolve(),
                "Unexpected module path: " + name)
    p = FakePrinter(GCodeDispatch.error)
    g = GCodeDispatch(p)
    p.objects["gcode"] = g
    t = FakeToolhead()
    p.objects["toolhead"] = t
    gm = GCodeMove(FakeConfig(p, "gcode_move"))
    p.objects["gcode_move"] = gm
    macro = PrinterGCodeMacro(FakeConfig(p, "gcode_macro"))
    p.objects["gcode_macro"] = macro
    p.objects["display_status"] = SimpleNamespace(message=None)
    p.objects["gcode_macro RatOS"] = SimpleNamespace(variables={"printable_x_max":400, "printable_y_max":400})
    cpa = SimpleNamespace(variables={"calculated": False})
    p.objects["gcode_macro CALCULATE_PRINTABLE_AREA"] = cpa
    # Native loaders must reject activation even in this fake printer.
    for module in (ratos, named_offsets):
        expect_error(ValueError, lambda m=module: m.load_config(FakeConfig(p, m.__name__)), "live config loader")
    cache_status = {"settings": {"printer":{"kinematics":"hybrid_corexy","invert_kinematics":True}},
                    "config": {}, "warnings": [], "save_config_pending": False, "save_config_pending_items": {}}
    p.objects["configfile"] = SimpleNamespace(get_status=lambda _: cache_status)
    fast = fastconfig.load_config(FakeConfig(p, "fastconfig"))
    p.objects["fastconfig"] = fast
    debug = []
    g.register_command("DEBUG_ECHO", lambda cmd: debug.append(cmd.get("MSG")))
    with tempfile.TemporaryDirectory(prefix="ratos-phase7b-") as work:
        root = Path(work)
        sd = root / "gcodes"
        sd.mkdir()
        (sd / "Fixture.GCODE").write_text("; synthetic fixture\n")
        (sd / "a.gcode").write_text("; one\n")
        (sd / "A.GCODE").write_text("; two\n")
        (root / "outside.gcode").write_text("; outside\n")
        (sd / "escape.gcode").symlink_to(root / "outside.gcode")
        p.objects["virtual_sdcard"] = SimpleNamespace(sdcard_dirname=str(sd),
            get_file_list=lambda _: [(f.name, f.stat().st_size) for f in sd.iterdir()])
        # Direct constructors are used exclusively in the fake-hardware test.
        core = ratos.RatOS(FakeConfig(p, "ratos"))
        p.objects["ratos"] = core
        named = named_offsets.NamedOffsetManager(FakeConfig(p, "named_offsets"))
        p.objects["named_offsets"] = named
        require(core.get_status()["safe_home_position"] == (None,None), "Unsafe preconnect status")
        p.send_event("klippy:connect")
        require(core.get_status()["safe_home_position"] == (None,None), "Uninitialized geometry accepted")
        require(gm.move_transform is named and named.next_transform is t, "Transform installation failed")
        require("GET_POSITION" in g.base_gcode_handlers and "SAVE_GCODE_STATE" in g.ready_gcode_handlers,
                "Native command overrides failed")
        p.send_event("klippy:ready")
        cpa.variables["calculated"] = True
        require(core.get_status()["safe_home_position"] == (200.,200.), "Synthetic macro status incorrect")
        # Use the real native dispatcher including extended-parameter parsing,
        # locking, command registration and nested debug calls.
        g.run_script("SET_NAMED_OFFSET NAME=hotend_thermal_expansion Z=0.25")
        g.run_script("SET_NAMED_OFFSET NAME=user_probe_z_offset Z=0.1")
        require(math.isclose(named.get_status()["combined_offset"].z, .35), "Combined offsets incorrect")
        require(len(debug) >= 2, "Nested debug calls not dispatched under lock")
        g.run_script("SAVE_GCODE_STATE NAME=phase7b")
        g.run_script("RESET_NAMED_OFFSET NAME=hotend_thermal_expansion")
        g.run_script("RESTORE_GCODE_STATE NAME=phase7b MOVE=0")
        require(math.isclose(named.get_status()["combined_offset"].z, .35), "Saved offsets not restored")
        # Unknown state/moving restore must fail before either native state or
        # named offsets are changed.
        old = copy.deepcopy(gm.saved_states)
        offsets = dict(named.offsets)
        expect_error(g.error, lambda:g.run_script("RESTORE_GCODE_STATE NAME=missing"), "unknown state")
        expect_error(g.error, lambda:g.run_script("RESTORE_GCODE_STATE NAME=phase7b MOVE=1"), "moving restore")
        require(gm.saved_states == old and named.offsets == offsets and not t.moves, "Restore rejection mutated state")
        # Native stepper_enable emits a zero-argument event, outside the G-code
        # lock. No nested script and no toolhead movement may occur.
        count = len(debug)
        p.send_event("stepper_enable:motor_off")
        require(math.isclose(named.get_status()["combined_offset"].z, .1), "Motor-off reset incorrect")
        require(len(debug) == count and not t.moves, "Motor-off issued script or move")
        # The real native Jinja status wrapper must see the actual three extras.
        ctx = macro.create_template_context()
        result = macro.env.from_string("{printer.ratos.safe_home_position[0]}|{printer.named_offsets.combined_offset.z}|{printer.fastconfig.settings.printer.invert_kinematics}").render(ctx)
        require(result == "200.0|0.1|True", "Macro status bridge incorrect: " + result)
        # Render the actual pinned DEBUG_ECHO and RATOS_ECHO macros, never run
        # their emitted script. Verify the debug path emits no movement.
        cfg = configparser.RawConfigParser(strict=False)
        cfg.read(source.parent / "macros/util.cfg")
        template = macro.env.from_string(cfg.get("gcode_macro DEBUG_ECHO", "gcode"))
        rendered = template.render(params={"PREFIX":"TEST","MSG":"hello"}, enabled=True, prefix_filter="")
        require('RATOS_ECHO PREFIX="DEBUG - TEST" MSG="hello" DEBUG=1' in rendered, "Actual DEBUG_ECHO render failed")
        echo = macro.env.from_string(cfg.get("gcode_macro RATOS_ECHO", "gcode")).render(params={"PREFIX":"TEST","MSG":"hello","DEBUG":"1"})
        require("RATOS_LOG" in echo and "CONSOLE_ECHO" in echo and "M117" not in echo, "Actual RATOS_ECHO debug render failed")
        path, size = core.get_gcode_file_info("fixture.gcode")
        require(path == str(sd / "Fixture.GCODE") and size > 0, "Case-insensitive path resolution failed")
        for bad in ("../outside.gcode", str(sd / "Fixture.GCODE"), "a.GCODE", "escape.gcode", ""):
            expect_error(g.error, lambda bad=bad: core.get_gcode_file_info(bad), "invalid file " + bad)
        require(not p.shutdowns and not t.moves, "Unexpected simulated shutdown/move")
        return {"actual_kalico_dispatcher": "passed", "actual_gcode_move_transform": "passed",
                "actual_jinja_status_bridge": "passed", "actual_debug_macros_rendered": "passed",
                "save_restore_no_move": "passed", "motor_off_outside_mutex": "passed",
                "virtual_sd_file_resolution": "passed", "preconnect_status": "passed",
                "live_loaders_rejected": True, "simulated_moves": len(t.moves)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("kalico", type=Path)
    parser.add_argument("cli_report", type=Path)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    source = a.repo / "configuration/klippy"
    lifecycle = qualified_lifecycle(a.repo.resolve(), a.kalico.resolve())
    report = {"stage": "phase7b-core-runtime-review", "hardware_tested": False, "operational": False,
              "printer_config_activated": False, "lifecycle": lifecycle,
              "postprocessor": inspect_cli(a.cli_report),
              "linked_load_blocked": ["ratos", "named_offsets"],
              "source_sha256": {name: hashlib.sha256((source / (name+".py")).read_bytes()).hexdigest()
                                 for name in ("ratos", "named_offsets", "fastconfig")}}
    a.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))

if __name__ == "__main__":
    main()
