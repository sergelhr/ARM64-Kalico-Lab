#!/usr/bin/env python3
"""Phase 7I: create and audit a review-only candidate. Never activate config."""
import copy
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phase7h"))
import audit_candidate as h

MARKER = "# Phase 7I: previous fan overrides, REVIEW ONLY, electrical verification pending."
FAN_NAMES = ("part_fan", "hotend_fan")
FAN_SECTIONS = tuple(h.REFERENCE[n]["section"] for n in FAN_NAMES)
SOURCE_SCHEMA = h.SCHEMA
REPORT_STAGE = "phase7i-custom-configuration-review"
BLOCKED = [
    "actual fan voltage, wiring, polarity, tachometer, PWM frequency and shutdown behavior",
    "heater/sensor wiring, limits and PID",
    "motor wiring/direction/current and belts/mechanical commissioning",
    "Beacon actual probe protocol, model, offsets and contact",
    "watchdog/power relay restoration and independent power-off protection",
    "live RatOS runtime and macro lifecycle; cross-MCU scheduling",
]
FLAGS = (
    "CONFIGURATOR_STATUS=preview-only", "MCU_FLASHING=blocked",
    "RATOS_CORE_LIVE_LOAD=blocked", "RATOS_BEACON_LIVE_LOAD=blocked",
    "RATOS_HOMING_LIVE_LOAD=blocked", "RATOS_HEAT_SOAK_LIVE_LOAD=blocked",
    "RATOS_RESONANCE_LIVE_LOAD=blocked",
    "PHASE7H_STATUS=export-installed-review-only",
    "PHASE7H_DOWNLOAD=direct-http-timeout",
)
MAX_JSON = 2097152
REPO = Path("/home/pi/ratos-configurator")
KALICO = Path("/home/pi/klipper")
HOME = Path("/home/pi")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_bounded(p):
    p = Path(p)
    h.require(p.is_file() and not p.is_symlink() and p.stat().st_size <= MAX_JSON,
              "Missing, symlink or oversized input: " + str(p))
    return p.read_bytes()


def check_base_report(raw, audit, files):
    h.require(audit.get("stage") == "phase7h-candidate-audit", "Wrong prior audit stage")
    for flag in ("operational", "hardware_tested", "printer_config_activated",
                 "activation_authorized", "full_runtime_tested"):
        h.require(audit.get(flag) is False, "Unexpected prior audit state: " + flag)
    h.require(audit.get("native_parser") is True
              and audit.get("all_reference_checks_match") is True
              and audit.get("mismatches") == [], "Phase 7H reference audit not passed")
    checks = audit.get("checks", [])
    h.require(len(checks) == 66 and all(c.get("matches_reference") is True for c in checks),
              "Expected all 66 reference checks passed")
    h.require(audit.get("bundle_sha256") == sha(raw), "Prior audit is for a different bundle")
    h.require(audit.get("exported_file_sha256") == {k: sha(v.encode()) for k, v in files.items()},
              "Prior audit does not match the generated files")


def guard():
    h.require(os.getuid() != 0 and os.getuid() == HOME.stat().st_uid,
              "Run this review as pi, not root")
    manifest = Path("/etc/ratos-kalico-build").read_text().splitlines()
    h.require(all(flag in manifest for flag in FLAGS), "Expected installed Phase 7H with all runtime guards")
    for directory in (HOME/"printer_data/config", Path("/var/lib/ratos-kalico-preview/config")):
        for name in ("printer.cfg", "RatOS.cfg"):
            p = directory/name
            h.require(not p.exists() and not p.is_symlink(), "Live/preview configuration present; refusing")
    for path, pin in ((REPO,h.CONFIGURATOR),(KALICO,h.HOST)):
        actual = subprocess.check_output(["git","-C",str(path),"rev-parse","HEAD"],text=True).strip()
        h.require(actual == pin, "Unexpected checkout commit: " + str(path))
    private = subprocess.check_output(["systemctl","show","-p","PrivateDevices","--value",
                                       "ratos-configurator"],text=True).strip()
    h.require(private == "yes", "Configurator device isolation is not enabled")


def override_text():
    # The override is derived only from the reviewed legacy reference, not from
    # a free-form user file or generated script. Controller fan already matches.
    lines = ["", "", MARKER]
    for name in FAN_NAMES:
        ref = h.REFERENCE[name]
        lines.append("[" + ref["section"] + "]")
        for key, value in ref["options"].items():
            lines.append(f"{key}: {value}")
        lines.append("")
    return "\n".join(lines) + "\n"


def make_candidate(bundle):
    original = h.validate_bundle(bundle)
    h.require("phase7i_review" not in bundle and MARKER not in original["printer.cfg"],
              "Already a Phase 7I candidate")
    result = copy.deepcopy(bundle)
    for f in result["files"]:
        if f["fileName"] == "printer.cfg":
            f["content"] = f["content"] + override_text()
    result["phase7i_review"] = {
        "stage": REPORT_STAGE,
        "previous_fan_reference_applied_for_review_only": True,
        "power_control_restored": False,
        "activation_authorized": False,
        "hardware_tested": False,
    }
    updated = h.validate_bundle(result)
    h.require({k:v for k,v in original.items() if k != "printer.cfg"} ==
              {k:v for k,v in updated.items() if k != "printer.cfg"}, "Unexpected generated file change")
    return result


def cfg_values(cfg, raw=False):
    return {(section, opt): value for section in cfg.sections()
            for opt, value in cfg.items(section, raw=raw)}


def verify_delta(before, after):
    left, right = cfg_values(before), cfg_values(after)
    deltas = []
    permitted = {(h.REFERENCE[n]["section"], k) for n in FAN_NAMES
                 for k in h.REFERENCE[n]["options"]}
    raw_left, raw_right = cfg_values(before, raw=True), cfg_values(after, raw=True)
    for key in raw_left.keys() | raw_right.keys():
        h.require(raw_left.get(key) == raw_right.get(key) or key in permitted,
                  "Unexpected raw config change: " + ".".join(key))
    for key in sorted(left.keys() | right.keys()):
        old, new = left.get(key), right.get(key)
        if old != new:
            h.require(key in permitted, "Unexpected effective config change: " + ".".join(key))
            deltas.append({"section":key[0],"option":key[1],"before":old,"after":new})
    h.require(deltas, "No effective changes; expected the original Phase 7H export")
    review = h.comparable_fans(after, h.aliases(after))
    h.require(review["all_explicit_values_match"], "Legacy fan values do not match")
    review["automatically_merged"] = True
    review["merged_in_review_bundle_only"] = True
    return deltas, review


def reviewed_fan_pin_inventory(cfg):
    """Review all explicit fan assignments against other physical pin options.
    Does not claim an exhaustive electrical or bus-sharing validation."""
    groups = h.aliases(cfg)
    physical = re.compile(r"^(?:mcu|toolboard_t0):P[A-K][0-9]{1,2}$")
    refs = {h.REFERENCE[n]["section"]: h.REFERENCE[n]["options"]
            for n in ("part_fan","hotend_fan","controller_fan")}
    inventory = {}
    for section in cfg.sections():
        if section == "board_pins" or section.startswith("board_pins "):
            continue
        for opt, val in cfg.items(section, raw=False):
            if opt not in ("pin","pins") and not opt.endswith(("_pin","_pins")):
                continue
            for value in re.split(r"[,\s]+", val.strip()):
                if not value:
                    continue
                normalized = h.normalize_pin(value, groups, polarity=False)
                if physical.fullmatch(normalized):
                    inventory.setdefault(normalized, []).append(f"{section}.{opt}")
    fans = {}
    for section, opts in refs.items():
        for opt, expected in opts.items():
            if not opt.endswith("pin"):
                continue
            full = h.normalize_pin(h.get(cfg,section,opt),groups)
            h.require(h.equivalent(full,expected), "Unexpected fan pin: " + section + "." + opt)
            pin = h.normalize_pin(h.get(cfg,section,opt),groups,polarity=False)
            owner = f"{section}.{opt}"
            h.require(inventory.get(pin) == [owner],
                      f"Reviewed fan pin conflict: {pin}: {inventory.get(pin)}")
            fans[owner] = {"physical_pin":pin,"with_polarity":full,"explicit_owners":inventory[pin]}
    h.require(len(fans)==6, "Unexpected fan pin inventory")
    return {"scope":"six reviewed explicit fan pins versus other explicit pin options",
            "all_reviewed_fan_pins_distinct":True,"assignments":fans,
            "hardware_verified":False,"full_pin_mux_validation":False}


def compare_include_trees(old, new):
    h.require("printer.cfg" in old and "printer.cfg" in new and old["printer.cfg"] != new["printer.cfg"],
              "Expected printer.cfg to change")
    h.require({k:v for k,v in old.items() if k != "printer.cfg"} ==
              {k:v for k,v in new.items() if k != "printer.cfg"},
              "Included template tree changed")


def output_review(raw, audit_raw, candidate, report, diff, parent=HOME):
    # An exclusively created, private directory; never write a machine-loadable
    # printer.cfg to disk permanently. Temporary native parser data is separate.
    parent = Path(parent)
    path = Path(tempfile.mkdtemp(prefix="ratos-phase7i-review-", dir=parent))
    payloads = {
        "original-phase7h-review.json": raw,
        "original-phase7h-audit.json": audit_raw,
        "phase7i-candidate.json": (json.dumps(candidate, indent=2, allow_nan=False)+"\n").encode(),
        "fan-overrides-review.diff": diff.encode(),
    }
    report["candidate_sha256"] = sha(payloads["phase7i-candidate.json"])
    payloads["phase7i-audit.json"] = (json.dumps(report, indent=2, allow_nan=False)+"\n").encode()
    for name, blob in payloads.items():
        with (path/name).open("xb") as f:
            f.write(blob)
        (path/name).chmod(0o600)
    return path


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: prepare_candidate.py ORIGINAL_PHASE7H_JSON PHASE7H_AUDIT_JSON")
    guard()
    raw, audit_raw = (read_bounded(p) for p in sys.argv[1:])
    bundle, audit = json.loads(raw), json.loads(audit_raw)
    original = h.validate_bundle(bundle)
    check_base_report(raw, audit, original)
    baseline, seen = h.parse(REPO,KALICO,original)
    h.require(seen == audit.get("include_sha256"), "Template tree differs from the accepted Phase 7H audit")
    initial = h.evaluate(baseline,seen,bundle["configuration"])
    h.require(initial["all_reference_checks_match"] and len(initial["checks"])==66,
              "Fresh Phase 7H audit failed")
    candidate = make_candidate(bundle)
    candidate["phase7i_review"]["original_bundle_sha256"] = sha(raw)
    updated = h.validate_bundle(candidate)
    after, after_seen = h.parse(REPO,KALICO,updated)
    compare_include_trees(seen,after_seen)
    deltas, fans = verify_delta(baseline,after)
    pins = reviewed_fan_pin_inventory(after)
    evaluation = h.evaluate(after,after_seen,candidate["configuration"])
    h.require(evaluation["all_reference_checks_match"] and len(evaluation["checks"])==66,
              "Revised native reference audit failed")
    h.require(not evaluation["power_review"]["generated_power_sections"], "Power control unexpectedly present")
    diff = "".join(difflib.unified_diff(original["printer.cfg"].splitlines(keepends=True),
                                         updated["printer.cfg"].splitlines(keepends=True),
                                         fromfile="original/printer.cfg",tofile="review-only/printer.cfg"))
    report = {
        "stage":REPORT_STAGE,"source_bundle_sha256":sha(raw),"source_audit_sha256":sha(audit_raw),
        "native_parser":True,"previous_parser_repeated":True,"reference_checks":evaluation["checks"],
        "all_reference_checks_match":True,"include_sha256":after_seen,"only_expected_fan_values_changed":True,
        "effective_deltas":deltas,"fan_review":fans,"fan_pin_review":pins,"serials":evaluation["serials"],
        "temperature_review":evaluation["temperature_review"],"runtime_review":evaluation["runtime_review"],
        "power_review":evaluation["power_review"],"blocked":BLOCKED,
        "hardware_tested":False,"operational":False,"printer_config_activated":False,
        "activation_authorized":False,"full_runtime_tested":False,
    }
    guard()
    path = output_review(raw,audit_raw,candidate,report,diff)
    print("Phase 7I review-only candidate:", path)
    print("66/66 reference checks and 6/6 explicit fan pin ownership checks passed")
    print("Legacy fan values matched; no configuration activated. Send phase7i-audit.json.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Phase 7I review blocked: " + str(exc)) from exc
