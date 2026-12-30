#!/usr/bin/env python3
"""Native Kalico parser + independent board pin/driver checks, never load extras."""
import json
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import sys

AXIS_PINS = {
    # Candidate assignments from pinned Manta M8P v2 board definitions,
    # not verified motor connector wiring on the actual machine.
    "x": ("PE6", "PE5", "PC14", "PC13"),
    "x1": ("PG13", "PG12", "PG15", "PG14"),
    "y": ("PE2", "PE1", "PE4", "PE3"),
    "y1": ("PB4", "PB3", "PB6", "PB5"),
    "z": ("PG9", "PD7", "PG11", "PG10"),
    "z1": ("PD4", "PD3", "PD6", "PD5"),
    "z2": ("PC7", "PC8", "PD2", "PC6"),
}

def parse(repo, kalico, entry):
    templates = (repo / "configuration").resolve()
    seen = set()
    for name, directory in (("klippy", kalico / "klippy"), ("klippy.extras", kalico / "klippy/extras")):
        if name not in sys.modules:
            package = ModuleType(name)
            package.__path__ = [str(directory)]
            sys.modules[name] = package
    from klippy.configfile import PrinterConfig
    with TemporaryDirectory(prefix="ratos-phase5-review-") as tmp:
        stage = Path(tmp).resolve()
        names = set()
        for f in entry["files"]:
            name = PurePosixPath(f["fileName"])
            assert name.parts and not name.is_absolute() and ".." not in name.parts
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
        return audit(cfg, seen, kalico)

def audit(cfg, seen, kalico):
    assert cfg.get("printer", "kinematics") == "hybrid_corexy"
    assert cfg.getboolean("printer", "invert_kinematics")
    assert cfg.has_section("z_tilt") and not cfg.has_section("quad_gantry_level")
    assert cfg.has_section("beacon") and not cfg.has_section("stepper_z3")
    assert not cfg.has_section("dual_carriage") and not cfg.has_section("extruder1")
    assert "printers/v-core-3-hybrid/400.cfg" in seen
    assert "z-probe/beacon.cfg" in seen
    assert cfg.get("stepper_z", "endstop_pin") == "probe:z_virtual_endstop"
    assert cfg.get("gcode_macro RatOS", "variable_home_y_first").lower() == "true"
    assert not cfg.getboolean("force_move", "enable_force_move")
    assert not cfg.getboolean("ratos", "allow_unknown_gcode_generator")
    aliases = {}
    for sec in cfg.sections():
        if sec.startswith("board_pins"):
            for mcu in cfg.get(sec, "mcu", fallback="mcu").split(","):
                group = aliases.setdefault(mcu.strip(), {})
                for assignment in cfg.get(sec, "aliases").split(","):
                    if "=" in assignment:
                        key, value = assignment.strip().split("=", 1)
                        group[key.strip()] = value.strip()
    def raw_pin(section, option):
        value = cfg.get(section, option).lstrip("!^~")
        mcu, pin = value.split(":", 1) if ":" in value else ("mcu", value)
        return mcu, aliases.get(mcu, {}).get(pin, pin)
    resolved_pins = {}
    expected_drivers = {f"tmc2209 stepper_{axis}" for axis in AXIS_PINS} | {"tmc2240 extruder"}
    assert {s for s in cfg.sections() if s.startswith("tmc")} == expected_drivers
    for axis, pins in AXIS_PINS.items():
        stepper = "stepper_" + axis
        fields = [raw_pin(stepper, k) for k in ("step_pin", "dir_pin", "enable_pin")]
        fields.append(raw_pin("tmc2209 " + stepper, "uart_pin"))
        assert fields == [("mcu", pin) for pin in pins], (axis, fields)
        resolved_pins[axis] = fields
    assert len({tuple(pin) for pins in resolved_pins.values() for pin in pins}) == 28
    tool, xstop = raw_pin("stepper_x", "endstop_pin")
    assert tool.startswith("toolboard") and xstop == "PA2", (tool, xstop)
    assert raw_pin("stepper_y", "endstop_pin") == ("mcu", "PF3")
    assert raw_pin("extruder", "step_pin") == (tool, "PB3")
    assert raw_pin("extruder", "dir_pin") == (tool, "PB4")
    assert raw_pin("extruder", "enable_pin") == (tool, "PC14")
    assert raw_pin("tmc2240 extruder", "uart_pin") == (tool, "PC13")
    assert cfg.getfloat("tmc2240 extruder", "rref") == 12000
    assert raw_pin("extruder", "heater_pin") == (tool, "PB9")
    assert raw_pin("extruder", "sensor_pin") == (tool, "PA1")
    assert cfg.get("extruder", "sensor_type") == "PT1000"
    assert cfg.getfloat("extruder", "pullup_resistor") == 2200
    assert cfg.getfloat("extruder", "rotation_distance") == 4.69
    assert cfg.getfloat("extruder", "max_power") == .995
    assert cfg.getfloat("extruder", "pwm_cycle_time") == .01
    assert raw_pin("filament_switch_sensor toolhead_filament_sensor_t0", "switch_pin") == (tool, "PA8")
    assert raw_pin("gcode_button filament_sensor_button", "pin") == (tool, "PA9")
    assert "CLOG" in cfg.get("gcode_button filament_sensor_button", "press_gcode")
    assert cfg.has_section("adxl345 " + tool)
    assert raw_pin("adxl345 " + tool, "cs_pin") == (tool, "PA4")
    assert cfg.getfloat("heater_bed", "min_temp") == 0
    assert cfg.getfloat("heater_bed", "max_temp") == 140
    serials = {}
    for sec in cfg.sections():
        if sec == "mcu" or sec.startswith("mcu ") or sec == "beacon":
            assert not cfg.has_option(sec, "canbus_uuid")
            serials[sec] = cfg.get(sec, "serial")
    assert {"mcu", "mcu " + tool, "beacon"} <= serials.keys()
    unresolved = []
    for name in sorted({s.split()[0] for s in cfg.sections()}):
        if name.startswith("stepper_") or name == "extruder":
            continue
        if not (kalico / "klippy/extras" / (name + ".py")).exists() and not (kalico / "klippy" / (name + ".py")).exists():
            unresolved.append(name)
    return {
        "operational": False, "hardware_tested": False, "native_parser_only": True,
        "kinematics": "hybrid_corexy", "inverted": True,
        "candidate_mainboard_pins": resolved_pins, "candidate_toolboard_xstop": [tool, xstop],
        "candidate_toolboard_driver": "TMC2240 UART", "candidate_serials": serials,
        "non_native_section_prefixes": unresolved, "include_files": sorted(seen),
        "blocked": ["actual motor slot/direction/current confirmation", "endstop electrical polarity",
                    "fan voltage and type", "heater and bed sensor and PID checks",
                    "Beacon extension API/runtime, mounting offsets, model/contact calibration",
                    "CM5 boot and USB enumeration", "RatOS macros/extras runtime qualification", "physical activation"]
    }

def check(repo, kalico, out):
    payload = json.loads((out / "generated-configs.json").read_text())
    assert payload["operational"] is False and payload["hardwareTested"] is False
    assert len(payload["results"]) == 1
    entry = payload["results"][0]
    assert entry["label"] == "ratrig-vcore32h-400-review"
    report = parse(repo, kalico, entry)
    (out / "configuration-audit.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Phase 5 parser review passed. Unresolved extras:", report["non_native_section_prefixes"])

if __name__ == "__main__":
    check(*(Path(x).resolve() for x in sys.argv[1:]))
