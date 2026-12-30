import configparser
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import prepare_candidate as i
import patch_navigation as nav

ORIGINAL = """[fan]
pin: toolboard_t0:PB0
enable_pin: toolboard_t0:PB14
tachometer_pin: ^toolboard_t0:PA14
tachometer_poll_interval: 0.0005
cycle_time: 0.00004
shutdown_speed: 1.0

[heater_fan toolhead_cooling_fan]
pin: toolboard_t0:PB15
heater: extruder
shutdown_speed: 1
cycle_time: 0.00004

[controller_fan controller_fan]
pin: PF6

[extruder]
heater_pin: toolboard_t0:PB9
sensor_pin: toolboard_t0:PA1
sensor_type: PT1000
"""


def bundle():
    return dict(schema=i.h.SCHEMA,host_commit=i.h.HOST,configurator_commit=i.h.CONFIGURATOR,
                operational=False,printer_config_activated=False,
                configuration={"printer":"v-core-3-hybrid","size":{"x":400,"y":400,"z":400},
                               "controlboard":"btt-manta-m8p-20",
                               "toolheads":[{"toolboard":"ldo-orbitool-o2s"}]},
                files=[{"fileName":"printer.cfg","content":"[include RatOS.cfg]\n"},
                       {"fileName":"RatOS.cfg","content":ORIGINAL},
                       {"fileName":"ratos-variables.cfg","content":"[Variables]\n"}])


def cfg(b):
    parser=configparser.RawConfigParser(strict=False)
    files=i.h.validate_bundle(b)
    parser.read_string(files["RatOS.cfg"])
    parser.read_string(files["printer.cfg"])
    return parser


class Review(unittest.TestCase):
    def test_append_only_and_exact_legacy_fan_values(self):
        src=bundle()
        original=copy.deepcopy(src)
        result=i.make_candidate(src)
        self.assertEqual(src,original)
        before,after=i.h.validate_bundle(src),i.h.validate_bundle(result)
        self.assertEqual(before["RatOS.cfg"],after["RatOS.cfg"])
        self.assertEqual(before["ratos-variables.cfg"],after["ratos-variables.cfg"])
        self.assertTrue(after["printer.cfg"].startswith(before["printer.cfg"]))
        deltas,fans=i.verify_delta(cfg(src),cfg(result))
        self.assertEqual(len(deltas),7)
        self.assertTrue(fans["all_explicit_values_match"])
        self.assertTrue(fans["merged_in_review_bundle_only"])
        self.assertFalse(result["phase7i_review"]["activation_authorized"])
        self.assertEqual(len(i.reviewed_fan_pin_inventory(cfg(result))["assignments"]),6)
        with self.assertRaises(ValueError):
            i.make_candidate(result)

    def test_hash_bound_audit(self):
        files=i.h.validate_bundle(bundle())
        raw=json.dumps(bundle()).encode()
        audit=dict(stage="phase7h-candidate-audit",operational=False,hardware_tested=False,
                   printer_config_activated=False,activation_authorized=False,full_runtime_tested=False,
                   native_parser=True,all_reference_checks_match=True,mismatches=[],
                   checks=[{"matches_reference":True} for _ in range(66)],
                   bundle_sha256=i.sha(raw),exported_file_sha256={k:i.sha(v.encode()) for k,v in files.items()})
        i.check_base_report(raw,audit,files)
        with self.assertRaises(ValueError):
            i.check_base_report(raw+b" ",audit,files)
        audit["checks"][0]["matches_reference"]=False
        with self.assertRaises(ValueError):
            i.check_base_report(raw,audit,files)

    def test_reject_unrelated_delta(self):
        before,after=cfg(bundle()),cfg(i.make_candidate(bundle()))
        after.set("extruder","sensor_type","Generic 3950")
        with self.assertRaises(ValueError):
            i.verify_delta(before,after)

    def test_pin_collision_detected_through_alias(self):
        result=cfg(i.make_candidate(bundle()))
        result.read_string("[board_pins toolboard]\nmcu: toolboard_t0\naliases: duplicate=PB12\n"
                           "[output_pin collision]\npin: !toolboard_t0:duplicate\n")
        with self.assertRaisesRegex(ValueError,"Reviewed fan pin conflict"):
            i.reviewed_fan_pin_inventory(result)

    def test_include_drift(self):
        i.compare_include_trees({"printer.cfg":"A","RatOS.cfg":"B"},{"printer.cfg":"C","RatOS.cfg":"B"})
        with self.assertRaises(ValueError):
            i.compare_include_trees({"printer.cfg":"A","RatOS.cfg":"B"},{"printer.cfg":"C","RatOS.cfg":"D"})

    def test_output_is_new_review_only_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=i.output_review(b"original",b"audit",bundle(),{},"diff",parent=root)
            q=i.output_review(b"original",b"audit",bundle(),{},"diff",parent=root)
            self.assertNotEqual(p,q)
            self.assertFalse((p/"printer.cfg").exists())
            result=json.loads((p/"phase7i-audit.json").read_text())
            self.assertEqual(result["candidate_sha256"],i.sha((p/"phase7i-candidate.json").read_bytes()))
            self.assertEqual((p/"original-phase7h-review.json").read_bytes(),b"original")
            self.assertEqual(p.stat().st_mode & 0o777,0o700)
            self.assertTrue(all(f.stat().st_mode & 0o777==0o600 for f in p.iterdir()))
            alias=root/"alias.json"
            alias.symlink_to(p/"phase7i-candidate.json")
            with self.assertRaises(ValueError):
                i.read_bounded(alias)

    def test_navigation_local_origin_validation(self):
        for url in ("http://192.168.1.123/", "http://printer.local", "http://127.0.0.1:8080/"):
            self.assertTrue(nav.validate_url(url).endswith("/"))
        for url in ("https://example.com/", "http://name:pw@192.168.1.123/", "javascript:alert(1)",
                    "http://192.168.1.123/path", "http://192.168.1.123/?token=a"):
            with self.assertRaises(ValueError):
                nav.validate_url(url)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/nav.REL
            p.parent.mkdir(parents=True)
            p.write_text("changed source")
            with self.assertRaises(RuntimeError):
                nav.patch(d,"http://192.168.1.123/")
            self.assertEqual(p.read_text(),"changed source")

    @unittest.skipUnless(os.environ.get("KALICO_PARSER_SOURCE"),"provide pinned native config parser")
    def test_native_fan_override_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d)
            (repo/"configuration").mkdir()
            b=bundle()
            c=i.make_candidate(b)
            kalico=Path(os.environ["KALICO_PARSER_SOURCE"])
            before,sa=i.h.parse(repo,kalico,i.h.validate_bundle(b))
            after,sb=i.h.parse(repo,kalico,i.h.validate_bundle(c))
            i.compare_include_trees(sa,sb)
            delta,fans=i.verify_delta(before,after)
            self.assertEqual(len(delta),7)
            self.assertTrue(fans["all_explicit_values_match"])
            self.assertTrue(i.reviewed_fan_pin_inventory(after)["all_reviewed_fan_pins_distinct"])


if __name__=="__main__":
    unittest.main()
