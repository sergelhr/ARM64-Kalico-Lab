import configparser
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import preflight as j


class Review(unittest.TestCase):
    def test_power_never_authorized(self):
        for fw in ("factory","alternative","unknown"):
            for wiring in ("normal","bypassed","unknown"):
                r=j.power_review(fw,wiring)
                self.assertEqual(r["status"],"blocked")
                self.assertFalse(r["automatic_power_cut_authorized"])
                self.assertFalse(r["physical_motion_heating_authorized"])
                self.assertFalse(r["host_halt_before_power_removal_verified"])
                self.assertEqual(r["cm5_supply"],"Manta M8P v2")

    def test_ps_on_ownership_via_alias(self):
        cfg=configparser.RawConfigParser()
        cfg.read_string("[board_pins mcu]\naliases: pwr=PD14\n[fan]\npin: PF6\n")
        r=j.inspect_ps_on(cfg)
        self.assertTrue(r["unassigned_in_review"])
        self.assertFalse(r["output_configured_by_tool"])
        cfg.read_string("[output_pin ps_on]\npin: !pwr\n")
        r=j.inspect_ps_on(cfg)
        self.assertFalse(r["unassigned_in_review"])
        self.assertEqual(r["explicit_owners"],["output_pin ps_on.pin"])

    def test_historical_bench_never_full_protocol(self):
        d=dict(stage="phase7g-native-protocol-review",host_commit=j.h.HOST,
               protocol_scope="identify-get_config-clocksync-only",both_read_only_protocols_passed=True,
               beacon_usb_identified=True,operational=False,hardware_tested=False,full_mcu_protocol_tested=False,
               cross_mcu_scheduling_tested=False,beacon_protocol_tested=False,printer_config_activated=False,
               boards={k:{"status":"identified","bench_protocol_compatible":True}
                       for k in ("btt-manta-m8p-20","ldo-orbitool-o2s-t0")})
        self.assertTrue(j.expected_protocol(d)["historical_not_live"])
        d["hardware_tested"]=True
        with self.assertRaises(ValueError):j.expected_protocol(d)

    def test_artifact_hashes_and_original_generator(self):
        b=dict(schema=j.h.SCHEMA,host_commit=j.h.HOST,configurator_commit=j.h.CONFIGURATOR,
               operational=False,printer_config_activated=False,
               configuration={"printer":"v-core-3-hybrid","size":400,"controlboard":"btt-manta-m8p-20",
                              "toolheads":[{"toolboard":"ldo-orbitool-o2s"}]},
               files=[{"fileName":"printer.cfg","content":"[include RatOS.cfg]\n"},
                      {"fileName":"RatOS.cfg","content":"[printer]\nkinematics: hybrid_corexy\n"}])
        raw=json.dumps(b).encode()
        files=j.h.validate_bundle(b)
        state=dict(operational=False,hardware_tested=False,printer_config_activated=False,
                   activation_authorized=False,full_runtime_tested=False)
        prior=dict(**state,stage="phase7h-candidate-audit",native_parser=True,all_reference_checks_match=True,
                   mismatches=[],checks=[{"matches_reference":True} for _ in range(66)],
                   bundle_sha256=j.i.sha(raw),exported_file_sha256={k:j.i.sha(v.encode()) for k,v in files.items()})
        audit_raw=json.dumps(prior).encode()
        cand=j.i.make_candidate(b)
        cand["phase7i_review"]["original_bundle_sha256"]=j.i.sha(raw)
        cand_raw=json.dumps(cand).encode()
        report=dict(**state,stage=j.i.REPORT_STAGE,native_parser=True,previous_parser_repeated=True,
                    only_expected_fan_values_changed=True,all_reference_checks_match=True,
                    source_bundle_sha256=j.i.sha(raw),source_audit_sha256=j.i.sha(audit_raw),
                    candidate_sha256=j.i.sha(cand_raw),
                    reference_checks=[{"matches_reference":True} for _ in range(66)],
                    fan_review={"all_explicit_values_match":True},
                    fan_pin_review={"all_reviewed_fan_pins_distinct":True,"assignments":dict.fromkeys(range(6),True)},
                    power_review={"prior_settings_merged":False,"generated_power_sections":[]})
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name,data in (("original-phase7h-review.json",raw),("original-phase7h-audit.json",audit_raw),
                              ("phase7i-candidate.json",cand_raw),("phase7i-audit.json",json.dumps(report).encode())):
                (root/name).write_bytes(data)
            self.assertEqual(j.verify_review(root)[0],cand)
            (root/"phase7i-candidate.json").write_bytes(cand_raw+b" ")
            with self.assertRaises(ValueError):j.verify_review(root)
            modified=dict(cand,operational=True)
            data=json.dumps(modified).encode()
            (root/"phase7i-candidate.json").write_bytes(data)
            report["candidate_sha256"]=j.i.sha(data)
            (root/"phase7i-audit.json").write_text(json.dumps(report))
            with self.assertRaises(ValueError):j.verify_review(root)


if __name__=="__main__":
    unittest.main()
