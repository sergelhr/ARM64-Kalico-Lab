#!/usr/bin/env python3
"""Read-only Phase 7J review. Never configure a relay, power output or printer."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"phase7i"))
import prepare_candidate as i

h=i.h
PS_ON="mcu:PD14"
REPORT="/var/lib/ratos-kalico-phase7g-review/protocol-audit.json"


def verify_review(directory):
    directory=Path(directory)
    raw=i.read_bounded(directory/"original-phase7h-review.json")
    audit_raw=i.read_bounded(directory/"original-phase7h-audit.json")
    candidate_raw=i.read_bounded(directory/"phase7i-candidate.json")
    report_raw=i.read_bounded(directory/"phase7i-audit.json")
    original, prior, candidate, report=map(json.loads,(raw,audit_raw,candidate_raw,report_raw))
    i.check_base_report(raw,prior,h.validate_bundle(original))
    h.require(report.get("stage")==i.REPORT_STAGE,"Wrong Phase 7I report")
    for flag in ("operational","hardware_tested","printer_config_activated","activation_authorized","full_runtime_tested"):
        h.require(report.get(flag) is False,"Unexpected Phase 7I state: "+flag)
    for flag in ("native_parser","previous_parser_repeated","only_expected_fan_values_changed","all_reference_checks_match"):
        h.require(report.get(flag) is True,"Phase 7I check not passed: "+flag)
    h.require(report.get("source_bundle_sha256")==i.sha(raw)
              and report.get("source_audit_sha256")==i.sha(audit_raw)
              and report.get("candidate_sha256")==i.sha(candidate_raw),"Artifact hashes do not match")
    recreated=i.make_candidate(original)
    recreated["phase7i_review"]["original_bundle_sha256"]=i.sha(raw)
    h.require(candidate==recreated,"Candidate differs from the exact Phase 7I generator")
    checks=report.get("reference_checks",[])
    h.require(len(checks)==66 and all(c.get("matches_reference") is True for c in checks),"Prior references not passed")
    h.require(report["fan_review"]["all_explicit_values_match"] is True
              and report["fan_pin_review"]["all_reviewed_fan_pins_distinct"] is True
              and len(report["fan_pin_review"]["assignments"])==6,"Prior fan review not passed")
    h.require(report["power_review"]["prior_settings_merged"] is False
              and report["power_review"]["generated_power_sections"]==[],"Power configuration unexpectedly present")
    return candidate,report,candidate_raw,report_raw


def expected_protocol(report):
    h.require(report.get("stage")=="phase7g-native-protocol-review" and report.get("host_commit")==h.HOST,
              "Wrong historical protocol report")
    h.require(report.get("protocol_scope")=="identify-get_config-clocksync-only"
              and report.get("both_read_only_protocols_passed") is True
              and report.get("beacon_usb_identified") is True,"Historical read-only protocol check not passed")
    for flag in ("operational","hardware_tested","full_mcu_protocol_tested","cross_mcu_scheduling_tested",
                 "beacon_protocol_tested","printer_config_activated"):
        h.require(report.get(flag) is False,"Unexpected historical protocol scope")
    boards=report.get("boards",{})
    h.require(set(boards)=={"btt-manta-m8p-20","ldo-orbitool-o2s-t0"}
              and all(b.get("status")=="identified" and b.get("bench_protocol_compatible") is True
                      for b in boards.values()),"Wrong historical board results")
    return {"scope":report["protocol_scope"],"both_read_only_protocols_passed":True,
            "historical_not_live":True,"beacon_usb_identified":True}


def inspect_ps_on(cfg):
    """Report explicit ownership only, never declare/reserve/drive an output."""
    groups=h.aliases(cfg)
    uses=[]
    for section in cfg.sections():
        if section=="board_pins" or section.startswith("board_pins "):
            continue
        for opt,val in cfg.items(section,raw=False):
            if opt not in ("pin","pins") and not opt.endswith(("_pin","_pins")):
                continue
            for token in re.split(r"[,\s]+",val.strip()):
                if token and h.normalize_pin(token,groups,polarity=False)==PS_ON:
                    uses.append(f"{section}.{opt}")
    return {"reference_pin":PS_ON,"explicit_owners":uses,"unassigned_in_review":not uses,
            "pin_mux_or_electrical_tested":False,"output_configured_by_tool":False}


def power_review(firmware, wiring):
    h.require(firmware in ("factory","alternative","unknown"),"Unrecognized relay firmware state")
    h.require(wiring in ("normal","bypassed","unknown"),"Unrecognized relay wiring state")
    return {
        "module":"BIGTREETECH Relay V1.2",
        "cm5_supply":"Manta M8P v2",
        "shared_supply_reported_by_owner":True,
        "firmware_family_owner_reported":firmware,
        "installed_firmware_exact_version_verified":False,
        "wiring_state_owner_reported":wiring,
        "normal_safety_wiring_physically_verified":False,
        "shutdown_timing_measured":False,
        "host_halt_before_power_removal_verified":False,
        "automatic_power_cut_authorized":False,
        "relay_bypass_is_not_an_operating_mode":True,
        "physical_motion_heating_authorized":False,
        "status":"blocked",
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review_directory",type=Path)
    parser.add_argument("--relay-firmware",choices=("factory","alternative","unknown"),required=True)
    parser.add_argument("--relay-wiring",choices=("normal","bypassed","unknown"),required=True)
    args=parser.parse_args()
    i.guard()
    directory=args.review_directory
    h.require(directory.is_dir() and not directory.is_symlink() and directory.resolve().parent==i.HOME
              and directory.name.startswith("ratos-phase7i-review-")
              and directory.stat().st_uid==os.getuid(),"Expected the original private Phase 7I review directory")
    candidate,report,candidate_raw,report_raw=verify_review(directory)
    protocol_path=Path(REPORT)
    h.require(protocol_path.is_file() and not protocol_path.is_symlink() and protocol_path.stat().st_uid==0
              and not protocol_path.stat().st_mode&0o022,"Historical protocol report is not root-owned/read-only")
    protocol=expected_protocol(json.loads(i.read_bounded(protocol_path)))
    cfg,seen=h.parse(i.REPO,i.KALICO,h.validate_bundle(candidate))
    h.require(seen==report["include_sha256"],"The Phase 7I include tree changed")
    result=h.evaluate(cfg,seen,candidate["configuration"])
    h.require(result["all_reference_checks_match"] and len(result["checks"])==66,"Fresh configuration checks failed")
    fanpins=i.reviewed_fan_pin_inventory(cfg)
    h.require(result["fan_review"]["all_explicit_values_match"] is True,"Fresh fan audit failed")
    pin=inspect_ps_on(cfg)
    h.require(pin["unassigned_in_review"] and not result["power_review"]["generated_power_sections"],
              "PS-ON or legacy power control is unexpectedly configured")
    i.guard()
    output={
        "stage":"phase7j-power-and-runtime-preflight",
        "candidate_sha256":i.sha(candidate_raw),"phase7i_audit_sha256":i.sha(report_raw),
        "native_parser":True,"all_reference_checks_match":True,"reference_checks":len(result["checks"]),
        "include_sha256":seen,"fan_pin_review":fanpins,"serials":result["serials"],
        "historical_mcu_protocol":protocol,"ps_on_review":pin,
        "power_review":power_review(args.relay_firmware,args.relay_wiring),
        "blocking_items":i.BLOCKED+["restore and physically verify normal relay safety wiring",
                                      "identify exact relay firmware and verified behavior",
                                      "review coordinated shutdown with shared host supply",
                                      "independent protection and safe recovery from faults"],
        "hardware_tested":False,"full_runtime_tested":False,"operational":False,
        "printer_config_activated":False,"activation_authorized":False,
    }
    # Exclusive private output only, not a printer configuration.
    out=Path(tempfile.mkdtemp(prefix="ratos-phase7j-preflight-",dir=i.HOME))/"phase7j-preflight.json"
    with out.open("x") as f:json.dump(output,f,indent=2,allow_nan=False);f.write("\n")
    out.chmod(0o600)
    print("Phase 7J read-only preflight:",out)
    print("Candidate and historical reports verified. Power/control commissioning BLOCKED.")
    print("No relay output, serial I/O, movement, heating, live config, or runtime enabled.")


if __name__=="__main__":
    try:main()
    except Exception as exc:raise SystemExit("Phase 7J preflight blocked: "+str(exc)) from exc
