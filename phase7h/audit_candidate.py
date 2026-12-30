#!/usr/bin/env python3
"""Offline review of a browser-exported candidate, never a live printer config."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace

HOST = "d13618c659f49b1a9235c80a5b16fc4cc6967952"
CONFIGURATOR = "9a820c035a4f112a5c78087ab343b5523be62831"
SCHEMA = "ratos-kalico-phase7h-review-v1"
ALLOWED = {"RatOS.cfg", "printer.cfg", "ratos-variables.cfg", "sensorless-homing-x.cfg", "sensorless-homing-y.cfg"}
AXIS_PINS = {
    "x": ("PE6", "PE5", "PC14", "PC13"),
    "x1": ("PG13", "PG12", "PG15", "PG14"),
    "y": ("PE2", "PE1", "PE4", "PE3"),
    "y1": ("PB4", "PB3", "PB6", "PB5"),
    "z": ("PG9", "PD7", "PG11", "PG10"),
    "z1": ("PD4", "PD3", "PD6", "PD5"),
    "z2": ("PC7", "PC8", "PD2", "PC6"),
}
BY_ID = {
    "mcu": "/dev/serial/by-id/usb-Klipper_stm32h723xx_btt-manta-m8p-20-if00",
    "mcu toolboard_t0": "/dev/serial/by-id/usb-Klipper_stm32f072xb_ldo-orbitool-o2s-t0-if00",
    "beacon": "/dev/beacon",
}
ALIASES = {"mcu": "/dev/RatOS/btt-manta-m8p-20",
           "mcu toolboard_t0": "/dev/RatOS/ldo-orbitool-o2s-t0", "beacon": "/dev/beacon"}
REFERENCE = json.loads((Path(__file__).parent / "fan-reference.json").read_text())


def beacon_path(devroot=Path("/dev"), sysroot=Path("/sys")):
    matches = sorted((devroot / "serial/by-id").glob("usb-Beacon_Beacon_RevH_*-if00"))
    if len(matches) != 1 or not matches[0].is_symlink():
        raise ValueError("Exactly one Beacon Rev H USB device is required")
    link = matches[0]
    target = link.resolve(strict=True)
    if target.parent != devroot or not re.fullmatch(r"ttyACM\d+", target.name) or not target.is_char_device():
        raise ValueError("Invalid Beacon serial device")
    node = (sysroot / "class/tty" / target.name / "device").resolve(strict=True)
    usb = next((p for p in (node, *node.parents)
                if (p / "idVendor").is_file() and (p / "idProduct").is_file()), None)
    if usb is None:
        raise ValueError("Beacon USB metadata missing")
    vendor, product, serial = [(usb / k).read_text().strip() for k in ("idVendor", "idProduct", "serial")]
    if (vendor.lower(), product.lower()) != ("04d8", "e72b") or not serial or link.name != f"usb-Beacon_Beacon_RevH_{serial}-if00":
        raise ValueError("Beacon USB identity mismatch")
    if link.resolve(strict=True) != target:
        raise ValueError("Beacon USB identity changed")
    return str(link)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def size_400(size):
    # The generator fixture uses a numeric ID; the actual wizard serializes
    # PrinterSizeDefinition as a three-dimensional object.
    if type(size) in (int, float):
        return size == 400
    if isinstance(size, str):
        return size == "400"
    return (isinstance(size, dict) and set(size) == {"x", "y", "z"}
            and all(type(size[k]) in (int, float) and size[k] == 400 for k in ("x", "y", "z")))


def validate_bundle(d):
    require(isinstance(d, dict) and d.get("schema") == SCHEMA, "Unknown export schema")
    require(d.get("host_commit") == HOST and d.get("configurator_commit") == CONFIGURATOR, "Pin mismatch")
    require(d.get("operational") is False and d.get("printer_config_activated") is False, "Not a review bundle")
    c = d["configuration"]
    require(isinstance(c, dict) and c.get("printer") == "v-core-3-hybrid"
            and size_400(c.get("size")) and c.get("controlboard") == "btt-manta-m8p-20",
            "Wrong printer / board")
    tools = c.get("toolheads", [])
    require(isinstance(tools, list) and len(tools) == 1 and tools[0].get("toolboard") == "ldo-orbitool-o2s",
            "Expected one Orbitool O2s")
    files = d["files"]
    require(isinstance(files, list) and 2 <= len(files) <= len(ALLOWED), "Invalid file inventory")
    contents = {}
    for item in files:
        require(isinstance(item, dict) and set(item) == {"fileName", "content"}, "Unexpected file fields")
        name, content = item["fileName"], item["content"]
        require(isinstance(name, str) and name in ALLOWED and name not in contents, "Unexpected or duplicate filename")
        require(isinstance(content, str) and 0 < len(content.encode()) <= 524288 and "\0" not in content,
                "Invalid config text")
        require("{!" not in content and "!!include" not in content, "Candidate include templating/script includes are not allowed")
        contents[name] = content
    require({"RatOS.cfg", "printer.cfg"} <= contents.keys(), "Missing required config")
    require(sum(len(x.encode()) for x in contents.values()) <= 1048576, "Bundle too large")
    return contents


def safe_include(source, spec, stage, templates):
    # Before native glob enumeration, confine its non-wildcard parent.
    require(not Path(spec).is_absolute(), "Absolute include rejected")
    require("**" not in spec, "Recursive include wildcard rejected")
    target = (Path(source).parent / spec).resolve()
    require(target.is_relative_to(stage) or target.is_relative_to(templates), "Include outside review tree")
    if Path(source).resolve().is_relative_to(stage):
        require(".." not in Path(spec).parts, "Candidate include traversal rejected")
    return target


def parse(repo, kalico, contents):
    templates = (repo / "configuration").resolve(strict=True)
    for name, directory in (("klippy", kalico / "klippy"), ("klippy.extras", kalico / "klippy/extras")):
        if name not in sys.modules:
            package = ModuleType(name)
            package.__path__ = [str(directory)]
            sys.modules[name] = package
    from klippy.configfile import PrinterConfig
    seen = {}
    with TemporaryDirectory(prefix="ratos-7h-inactive-") as tmp:
        stage = Path(tmp).resolve()
        for name, content in contents.items():
            (stage / name).write_text(content)
        (stage / "RatOS").symlink_to(templates, target_is_directory=True)

        class ReviewParser(PrinterConfig):
            def _read_config_file(self, filename):
                resolved = Path(filename).resolve(strict=True)
                require(resolved.is_relative_to(stage) or resolved.is_relative_to(templates),
                        "Include outside review tree")
                require(resolved.is_file() and resolved.suffix == ".cfg" and resolved.stat().st_size <= 1048576,
                        "Unexpected include file")
                text = super()._read_config_file(filename)
                label = ("RatOS/" + str(resolved.relative_to(templates))
                         if resolved.is_relative_to(templates) else str(resolved.relative_to(stage)))
                seen[label] = hashlib.sha256(resolved.read_bytes()).hexdigest()
                require(len(seen) <= 500, "Too many includes")
                return text

            def _resolve_include(self, source_filename, include_spec, fileconfig, visited, include_vars):
                safe_include(source_filename, include_spec.strip(), stage, templates)
                return super()._resolve_include(source_filename, include_spec, fileconfig, visited, include_vars)

            def _render_include(self, data, filename, include_vars):
                if not Path(filename).resolve().is_relative_to(templates):
                    require("{!" not in data, "Candidate include rendering rejected")
                    return data
                return super()._render_include(data, filename, include_vars)

        dummy = SimpleNamespace(lookup_object=lambda name: SimpleNamespace(ready_gcode_handlers={"SAVE_CONFIG": None}))
        parser = ReviewParser(dummy)
        top = stage / "printer.cfg"
        cfg = parser._build_config_wrapper(parser._read_config_file(top), str(top)).fileconfig
        return cfg, seen


def get(cfg, section, option):
    if not cfg.has_section(section):
        return None
    return cfg.get(section, option, fallback=None)


def aliases(cfg):
    groups = {}
    for section in cfg.sections():
        if section == "board_pins" or section.startswith("board_pins "):
            for mcu in cfg.get(section, "mcu", fallback="mcu").split(","):
                group = groups.setdefault(mcu.strip(), {})
                for assignment in cfg.get(section, "aliases").split(","):
                    if "=" in assignment:
                        key, val = [x.strip() for x in assignment.split("=", 1)]
                        require(key not in group or group[key] == val, "Conflicting board alias: " + key)
                        group[key] = val
    return groups


def normalize_pin(value, groups, polarity=True):
    if value is None:
        return None
    value = value.strip()
    flags = value[:len(value)-len(value.lstrip("!^~"))]
    body = value.lstrip("!^~")
    mcu, pin = body.split(":", 1) if ":" in body else ("mcu", body)
    visited = set()
    while pin in groups.get(mcu, {}):
        if pin in visited:
            raise ValueError("Cyclic pin alias")
        visited.add(pin)
        pin = groups[mcu][pin]
    return (flags if polarity else "") + mcu + ":" + pin


def equivalent(value, expected):
    if value is None:
        return False
    if value.strip().casefold() == expected.strip().casefold():
        return True
    try:
        a, b = float(value), float(expected)
        return math.isfinite(a) and math.isfinite(b) and math.isclose(a, b, rel_tol=1e-8, abs_tol=1e-12)
    except ValueError:
        return False


def comparable_fans(cfg, groups):
    result = {}
    for name in ("part_fan", "hotend_fan", "controller_fan"):
        ref = REFERENCE[name]
        section = ref["section"]
        values = {}
        for opt, expected in ref["options"].items():
            actual = get(cfg, section, opt)
            normalized = normalize_pin(actual, groups) if opt.endswith("pin") else actual
            values[opt] = dict(previous=expected, generated=actual, resolved=normalized,
                               matches=equivalent(normalized, expected))
        result[name] = dict(section=section, options=values,
                            matches_previous=all(v["matches"] for v in values.values()))
    return dict(reference=REFERENCE["source"], comparisons=result,
                all_explicit_values_match=all(v["matches_previous"] for v in result.values()),
                original_override_text=REFERENCE["original_printer_cfg_override_review_only"],
                automatically_merged=False, hardware_verified=False)


def evaluate(cfg, seen, selection):
    groups = aliases(cfg)
    checks = []
    def check(name, ok, actual=None, expected=None):
        checks.append(dict(check=name, matches_reference=bool(ok), actual=actual, expected=expected))
    def eq(section, opt, expected):
        actual = get(cfg, section, opt)
        check(section + "." + opt, equivalent(actual, expected), actual, expected)
    def pin(section, opt, expected):
        actual = normalize_pin(get(cfg, section, opt), groups, polarity=False)
        check(section + "." + opt, actual == expected, actual, expected)
        return actual

    eq("printer", "kinematics", "hybrid_corexy")
    eq("printer", "invert_kinematics", "True")
    check("V-Core 3.2H 400 template", "RatOS/printers/v-core-3-hybrid/400.cfg" in seen)
    for axis in ("x", "y", "z"):
        check("stepper_" + axis + ".position_max review", get(cfg, "stepper_"+axis, "position_max") is not None,
              get(cfg, "stepper_"+axis, "position_max"), "400 mm nominal; actual limits require calibration")
    check("3-point Z tilt, single extruder", cfg.has_section("z_tilt") and not any(
        cfg.has_section(s) for s in ("quad_gantry_level", "stepper_z3", "dual_carriage", "extruder1")))
    eq("force_move", "enable_force_move", "False")
    eq("ratos", "allow_unknown_gcode_generator", "False")
    actual_drivers = sorted(s for s in cfg.sections() if s.startswith("tmc"))
    expected_drivers = sorted([f"tmc2209 stepper_{a}" for a in AXIS_PINS] + ["tmc2240 extruder"])
    check("driver sections", actual_drivers == expected_drivers, actual_drivers, expected_drivers)
    motion = {}
    used = []
    for axis, pins in AXIS_PINS.items():
        section = "stepper_" + axis
        names = ("step_pin", "dir_pin", "enable_pin", "uart_pin")
        values = [pin(section if i < 3 else "tmc2209 " + section, opt, "mcu:"+pins[i])
                  for i, opt in enumerate(names)]
        used.extend(v for v in values if v)
        motion[axis] = dict(pins=dict(zip(names, values)), direction=get(cfg, section, "dir_pin"),
                            current=get(cfg, "tmc2209 "+section, "run_current"),
                            rotation_distance=get(cfg, section, "rotation_distance"),
                            microsteps=get(cfg, section, "microsteps"))
    for section, opt, expected in (
        ("extruder", "step_pin", "toolboard_t0:PB3"), ("extruder", "dir_pin", "toolboard_t0:PB4"),
        ("extruder", "enable_pin", "toolboard_t0:PC14"), ("tmc2240 extruder", "uart_pin", "toolboard_t0:PC13"),
        ("stepper_x", "endstop_pin", "toolboard_t0:PA2"), ("stepper_y", "endstop_pin", "mcu:PF3"),
        ("extruder", "heater_pin", "toolboard_t0:PB9"), ("extruder", "sensor_pin", "toolboard_t0:PA1"),
        ("filament_switch_sensor toolhead_filament_sensor_t0", "switch_pin", "toolboard_t0:PA8"),
        ("gcode_button filament_sensor_button", "pin", "toolboard_t0:PA9"),
        ("adxl345 toolboard_t0", "cs_pin", "toolboard_t0:PA4")):
        v = pin(section, opt, expected)
        if v:
            used.append(v)
    check("distinct reviewed physical pins", len(used) == len(set(used)), used)
    eq("tmc2240 extruder", "rref", "12000")
    eq("extruder", "sensor_type", "PT1000")
    eq("extruder", "pullup_resistor", "2200")
    eq("extruder", "rotation_distance", "4.69")
    eq("stepper_z", "endstop_pin", "probe:z_virtual_endstop")
    tool = selection["toolheads"][0]
    for key, expected in (("extruder", "orbiter-2-5"), ("hotend", "rapido-2-uhf-pt1000"),
                          ("probe", "beacon"), ("thermistor", "PT1000"), ("xEndstop", "endstop-toolboard"),
                          ("yEndstop", "endstop")):
        check("wizard selection." + key, tool.get(key) == expected, tool.get(key), expected)
    fil = tool.get("filamentSensor")
    check("wizard filament sensor", isinstance(fil, dict) and fil.get("id") == "orbiter-smart-sensor"
          and fil.get("connectedTo") == "toolboard", fil, "orbiter-smart-sensor on toolboard")
    serials = {}
    paths = dict(BY_ID)
    try:
        paths["beacon"] = beacon_path()
    except (OSError, ValueError):
        paths["beacon"] = None
    for section, expected in paths.items():
        value = get(cfg, section, "serial")
        identity_ok = expected is not None and value in (expected, ALIASES[section])
        # Exact alias/USB comparison without opening the device.
        matched = False
        if identity_ok:
            try:
                matched = Path(value).resolve(strict=True) == Path(expected).resolve(strict=True)
            except OSError:
                pass
        serials[section] = dict(configured=value, expected_by_id=expected, observed_path_match=matched)
        check(section + " serial path", matched, value, expected)
    check("no CAN MCU entries", not any(cfg.has_option(s, "canbus_uuid") for s in cfg.sections()
                                        if s == "mcu" or s.startswith("mcu ")))
    fans = comparable_fans(cfg, groups)
    return dict(checks=checks, all_reference_checks_match=all(c["matches_reference"] for c in checks),
                mismatches=[c for c in checks if not c["matches_reference"]], motion=motion,
                serials=serials, fan_review=fans,
                temperature_review={s: {k:get(cfg, s, k) for k in ("heater_pin","sensor_pin","sensor_type",
                    "pullup_resistor","min_temp","max_temp","max_power","control","pid_kp","pid_ki","pid_kd")}
                    for s in ("extruder","heater_bed")},
                beacon_review={k:get(cfg, "beacon", k) for k in ("serial","x_offset","y_offset",
                    "default_probe_method","contact_max_hotend_temperature")},
                runtime_review={
                    "guarded_extensions_present": [s for s in cfg.sections() if s.split()[0] in
                        {"ratos", "named_offsets", "ratos_homing", "beacon_mesh", "beacon_true_zero_correction",
                         "beacon_user_z_offset", "beacon_adaptive_heat_soak", "resonance_generator"}],
                    "loaders_not_invoked": True, "activation_authorized": False},
                power_review={
                    "prior_backup_has_custom_power_relay": True,
                    "generated_power_sections": [s for s in cfg.sections()
                        if s.lower() in {"output_pin printer_power", "gcode_macro shutdown_printer", "gcode_macro _shutdown_cm5"}],
                    "prior_settings_merged": False, "watchdog_review_required": True},
                sections=cfg.sections())


def main():
    if len(sys.argv) != 2 or os.getuid() == 0:
        raise SystemExit("Run as pi: audit_candidate.py review.json")
    src = Path(sys.argv[1])
    require(src.is_file() and src.stat().st_size <= 2097152, "Missing or oversized review JSON")
    repo, kalico = Path("/home/pi/ratos-configurator"), Path("/home/pi/klipper")
    for path, pin in ((repo, CONFIGURATOR), (kalico, HOST)):
        actual = subprocess.check_output(["git","-C",str(path),"rev-parse","HEAD"],text=True).strip()
        require(actual == pin, "Unexpected checkout commit")
    for directory in (Path("/home/pi/printer_data/config"), Path("/var/lib/ratos-kalico-preview/config")):
        for name in ("printer.cfg", "RatOS.cfg"):
            p = directory / name
            require(not p.exists() and not p.is_symlink(), "Live/preview configuration present; refusing")
    raw = src.read_bytes()
    result = dict(stage="phase7h-candidate-audit", bundle_sha256=hashlib.sha256(raw).hexdigest(),
                  operational=False, hardware_tested=False, printer_config_activated=False,
                  full_runtime_tested=False, activation_authorized=False, native_parser=False)
    try:
        bundle = json.loads(raw)
        contents = validate_bundle(bundle)
        cfg, seen = parse(repo, kalico, contents)
        result.update(native_parser=True, include_sha256=seen,
                      exported_file_sha256={k:hashlib.sha256(v.encode()).hexdigest() for k,v in contents.items()})
        result.update(evaluate(cfg, seen, bundle["configuration"]))
        result["blocked"] = ["actual motor wiring / direction / current", "actual fan voltage, polarity, tachometer",
                             "watchdog/power relay restoration and independent safety review",
                             "heater/sensor wiring and PID", "Beacon model/offset/contact commissioning",
                             "macro/runtime qualification and cross-MCU scheduling"]
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except Exception as exc:
        result["error"] = str(exc)[:500]
        print(json.dumps(result, indent=2, allow_nan=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
