#!/usr/bin/env python3
"""Read-only native hybrid XY inspection. Never sends G-code or config writes."""
import configparser
import json
import math
from pathlib import Path
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "phase7h"))
from audit_candidate import aliases, normalize_pin

# Reviewed Phase 8D1 Manta mapping, not a physical direction measurement.
PINS = {
    "stepper_x": ("PE6", "PE5", "!PC14", "PC13"),
    "stepper_x1": ("PG13", "PG12", "!PG15", "PG14"),
    "stepper_y": ("PE2", "!PE1", "!PE4", "PE3"),
    "stepper_y1": ("PB4", "PB3", "!PB6", "PB5"),
}


def inspect(cfg):
    groups = aliases(cfg)
    checks = []
    rows = {}
    def check(label, actual, expected):
        checks.append(dict(check=label, actual=actual, expected=expected,
                           passed=actual == expected))
    check("kinematics", cfg.get("printer", "kinematics", fallback=None), "hybrid_corexy")
    check("invert_kinematics", cfg.getboolean("printer", "invert_kinematics", fallback=None), True)
    all_pins = []
    for name, pins in PINS.items():
        driver = "tmc2209 " + name
        row = {}
        for (section, option), pin in zip(
            [(name, "step_pin"), (name, "dir_pin"), (name, "enable_pin"), (driver, "uart_pin")], pins
        ):
            actual = normalize_pin(cfg.get(section, option, fallback=None), groups)
            flags = "!" if pin.startswith("!") else ""
            expected = flags + "mcu:" + pin.lstrip("!")
            row[option] = actual
            check(name + "." + option, actual, expected)
            all_pins.append(actual.lstrip("!^~") if actual else None)
        for section, option, expected in ((driver, "run_current", 1.1),
                                           (name, "microsteps", 64)):
            actual = cfg.getfloat(section, option, fallback=None)
            row[option] = actual
            check(name + "." + option, actual, expected)
        distance = cfg.getfloat(name, "rotation_distance", fallback=None)
        row["rotation_distance"] = distance
        check(name + ".finite_positive_rotation_distance", distance is not None and math.isfinite(distance) and distance > 0, True)
        rows[name] = row
    check("unique XY motor pins", len(set(all_pins)) if None not in all_pins else 0, 16)
    return dict(stage="phase10-native-xy-review", all_native_xy_checks_passed=all(c["passed"] for c in checks),
                checks=checks, motors=rows,
                force_move_enabled=cfg.getboolean("force_move", "enable_force_move", fallback=False),
                physical_direction_tested=False, homing_tested=False, operational=False)


def get_live():
    objects = ["configfile", "webhooks", "toolhead", "extruder", "heater_bed"]
    url = "http://127.0.0.1:7125/printer/objects/query?" + "&".join(map(urllib.parse.quote, objects))
    with urllib.request.urlopen(url, timeout=10) as r:
        status = json.load(r)["result"]["status"]
    c = configparser.RawConfigParser(interpolation=None)
    c.read_dict(status["configfile"]["config"])
    result = inspect(c)
    result["klippy_state"] = status["webhooks"]["state"]
    result["homed_axes"] = status["toolhead"]["homed_axes"]
    result["heaters"] = {name: {k: status[name][k] for k in ("temperature", "target", "power")}
                         for name in ("extruder", "heater_bed")}
    result["cold_zero_demand"] = all(
        math.isfinite(h["temperature"]) and 0 <= h["temperature"] <= 40 and
        h["target"] == 0 and h["power"] == 0 for h in result["heaters"].values()
    )
    return result


if __name__ == "__main__":
    try:
        report = get_live()
        print(json.dumps(report, indent=2))
        if not report["all_native_xy_checks_passed"] or report["klippy_state"] != "ready":
            sys.exit(1)
    except Exception as exc:
        sys.exit("XY read-only review failed: " + str(exc))
