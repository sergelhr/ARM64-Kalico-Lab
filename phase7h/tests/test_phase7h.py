import configparser
import json
import os
from pathlib import Path
import tempfile
import unittest
import sys

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "phase7h"))
import audit_candidate as a
import patch_export as p
import patch_size_hotfix as h
import patch_download_hotfix as download
import shutil
import subprocess


def bundle():
    return dict(schema=a.SCHEMA, host_commit=a.HOST, configurator_commit=a.CONFIGURATOR,
                operational=False, printer_config_activated=False,
                configuration={"printer":"v-core-3-hybrid", "size":400, "controlboard":"btt-manta-m8p-20",
                               "toolheads":[{"toolboard":"ldo-orbitool-o2s"}]},
                files=[{"fileName":"printer.cfg","content":"[include RatOS.cfg]\n"},
                       {"fileName":"RatOS.cfg","content":"[printer]\nkinematics: hybrid_corexy\n"}])


class Review(unittest.TestCase):
    def test_bundle_and_untrusted_paths(self):
        self.assertEqual(set(a.validate_bundle(bundle())), {"printer.cfg", "RatOS.cfg"})
        for name in ("../../printer.cfg", "/etc/passwd", "RatOS/config.cfg", "printer.cfg", "moonraker.conf"):
            d = bundle()
            d["files"].append({"fileName":name, "content":"test"})
            with self.assertRaises(ValueError):
                a.validate_bundle(d)

    def test_actual_wizard_size_shapes(self):
        for size in (400, "400", {"x": 400, "y": 400, "z": 400}):
            d = bundle()
            d["configuration"]["size"] = size
            self.assertEqual(set(a.validate_bundle(d)), {"printer.cfg", "RatOS.cfg"})
        for size in (None, True, 350, "400.0", {"x": 400, "y": 400, "z": 399},
                     {"x": 400, "y": 400}, {"x": 400, "y": 400, "z": "400"}):
            d = bundle()
            d["configuration"]["size"] = size
            with self.assertRaises(ValueError):
                a.validate_bundle(d)
        self.assertIn(h.NEW, p.API)
        self.assertNotIn(h.OLD, p.API)

    def test_summary_reads_bench_report_not_live_usb(self):
        template = p.BUTTON
        for board in ("toolboard", "controlboard"):
            template += (
                f"const {board}Detected = trpc.mcu.detect.useQuery(\n\t);\n"
                f"{board}Detected.data === true ? 'green' : 'red'\n"
                f"{board}Detected.data === true ? 'Detected' : 'Not detected'\n"
                f"!{board}Detected.data\n"
                f"The selected {board} is not detected. Firmware and physical connectivity remain unverified.\n"
            )
        fixed = p.review_board_reports(template)
        self.assertIn("saved read-only bench report, not current USB connectivity", fixed)
        self.assertNotIn("mcu.detect", fixed)
        self.assertNotIn("Not detected", fixed)
        for b in ("toolboard", "controlboard"):
            self.assertIn(f"{b}Report = trpc.mcu.firmwareReview.useQuery", fixed)
            self.assertIn(f"{b}Report.data?.bench_protocol_compatible === true", fixed)
            self.assertIn(f"{b}Report.data?.dictionary_matches === true", fixed)
            self.assertIn(f"{b}Report.data?.source_commit_matches === true", fixed)
            self.assertIn(f"{b}BenchPassed ? 'Bench passed (last check)'", fixed)

    def test_incremental_hotfix_refuses_unknown_sources(self):
        with tempfile.TemporaryDirectory() as d:
            for rel in ("src/server/routers/printer.ts", "src/components/setup-steps/wizard-complete.tsx"):
                path = Path(d)/rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("changed")
            with self.assertRaises(RuntimeError):
                h.patch(d)
            self.assertTrue(all(path.read_text() == "changed" for path in Path(d).rglob("*.ts*")))

    def test_direct_download_patch_and_unknown_source(self):
        fixed = p.direct_download(p.HOOK + p.BUTTON)
        self.assertIn("fetch('/configure/api/trpc/printer.exportReviewBundle'", fixed)
        self.assertNotIn("exportReview.", fixed)
        self.assertIn("controller.abort(), 30000", fixed)
        self.assertIn("setReviewLoading(false)", fixed)
        self.assertIn('role="alert"', fixed)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/download.REL
            f.parent.mkdir(parents=True)
            f.write_text("unknown source")
            with self.assertRaises(RuntimeError):
                download.patch(d)
            self.assertEqual(f.read_text(), "unknown source")

    @unittest.skipUnless(shutil.which("node"), "Node for browser hook mock")
    def test_browser_hook_success_error_timeout(self):
        js = p.DIRECT_HOOK.replace("useState<string | null>", "useState")
        prefix = r"""
const assert = require('node:assert/strict');
async function run(mode) {
    const states = [];
    let called = 0, clicks = 0, downloaded = null;
    const useState = initial => {
        const i = states.length;
        states.push(initial);
        return [initial, next => { states[i] = next; }];
    };
    const serializedPrinterConfiguration = {size:{x:400,y:400,z:400}};
    const window = {
        setTimeout: (f, ms) => setTimeout(f, ms === 30000 ? 5 : 0),
        clearTimeout,
    };
    const URL = {createObjectURL: blob => { downloaded = blob; return 'blob:mock'; }, revokeObjectURL: () => {}};
    const link = {click: () => clicks++, remove: () => {}};
    const document = {createElement: tag => link, body: {appendChild: () => {}}};
    const fetch = async (path, req) => {
        called++;
        assert.equal(path, '/configure/api/trpc/printer.exportReviewBundle');
        assert.equal(req.method, 'POST');
        assert.deepEqual(JSON.parse(req.body).config, serializedPrinterConfiguration);
        if (mode === 'timeout') return await new Promise((ok, no) => req.signal.addEventListener('abort', () => no(new Error('abort'))));
        if (mode === 'error') return {ok:false,status:500,json:async()=>({error:{message:'server failed'}})};
        return {ok:true,status:200,json:async()=>({result:{data:{schema:'ratos-kalico-phase7h-review-v1',operational:false,printer_config_activated:false,files:[]}}})};
    };
"""
        suffix = r"""
    await downloadReview();
    assert.equal(called, 1);
    assert.equal(states[0], false);
    assert.equal(clicks, mode === 'success' ? 1 : 0);
    if (mode === 'success') {
        assert.equal(link.download, 'ratos-kalico-phase7h-review.json');
        assert.equal(JSON.parse(await downloaded.text()).operational,false);
        assert.equal(states[1],null);
        assert.match(states[2], /Downloads/);
    } else {
        assert.match(states[1], mode === 'timeout' ? /timed out/ : /server failed/);
    }
}
(async () => { for (const mode of ['success','error','timeout']) await run(mode); })()
.catch(err => { console.error(err); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-"], input=prefix+js+suffix, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_template_and_activation_rejected(self):
        for text in ("{! unsafe !}", "gcode: !!include /etc/passwd"):
            d = bundle()
            d["files"][1]["content"] = text
            with self.assertRaises(ValueError): a.validate_bundle(d)
        d = bundle()
        d["operational"] = True
        with self.assertRaises(ValueError): a.validate_bundle(d)

    def test_include_confinement(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            stage, templates = base/"stage", base/"templates"
            stage.mkdir(); templates.mkdir()
            (stage/"RatOS").symlink_to(templates, target_is_directory=True)
            self.assertEqual(a.safe_include(stage/"printer.cfg", "RatOS/macros/*.cfg", stage, templates),
                             templates/"macros/*.cfg")
            for bad in ("/etc/passwd", "../secrets.cfg", "RatOS/../../secret.cfg", "RatOS/**/*.cfg"):
                with self.assertRaises(ValueError):
                    a.safe_include(stage/"printer.cfg", bad, stage, templates)
            self.assertEqual(a.safe_include(templates/"printers/v-core-3-hybrid/a.cfg", "../base.cfg", stage, templates),
                             templates/"printers/base.cfg")

    def test_custom_fans_preserved_with_polarity(self):
        cfg = configparser.RawConfigParser()
        text = a.REFERENCE["original_printer_cfg_override_review_only"] + "heater: extruder\nshutdown_speed: 1\n"
        cfg.read_string(text + "\n[controller_fan controller_fan]\npin: PF6\n")
        groups = {"toolboard_t0":{"4p_fan_part_cooling_pin":"PB0",
            "4p_fan_part_cooling_enable_pin":"PB14", "4p_fan_part_cooling_tach_pin":"PA14",
            "fan_toolhead_cooling_pin":"PB15"}}
        result = a.comparable_fans(cfg, groups)
        self.assertTrue(result["all_explicit_values_match"])
        self.assertFalse(result["automatically_merged"])
        cfg.set("heater_fan toolhead_cooling_fan", "pin", "toolboard_t0:PB15")
        cfg.remove_option("heater_fan toolhead_cooling_fan", "tachometer_pin")
        result = a.comparable_fans(cfg, groups)
        opts = result["comparisons"]["hotend_fan"]["options"]
        self.assertFalse(opts["pin"]["matches"])
        self.assertFalse(opts["tachometer_pin"]["matches"])
        self.assertFalse(result["all_explicit_values_match"])

    def test_pin_alias_and_cycle(self):
        self.assertEqual(a.normalize_pin("^toolboard_t0:x", {"toolboard_t0":{"x":"PA2"}}), "^toolboard_t0:PA2")
        with self.assertRaises(ValueError):
            a.normalize_pin("a", {"mcu":{"a":"b","b":"a"}})

    def test_route_download_only(self):
        self.assertIn("getFilesToWrite(await deserializePrinterConfiguration(c))", p.API)
        self.assertIn("files.length > allowed.size", p.API)
        for token in ("writeFile", "savePrinterSettings", "generateKlipperConfiguration", "klipperRestart", "runSudoScript", "exec("):
            self.assertNotIn(token,p.API)
        self.assertIn("URL.createObjectURL", p.HOOK)
        self.assertIn("link.download", p.HOOK)
        self.assertNotIn("saveConfiguration", p.HOOK)

    def test_no_partial_patch_on_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            for rel in p.BEFORE:
                path = Path(d)/rel
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text("changed")
            with self.assertRaises(RuntimeError): p.patch(d)
            self.assertTrue(all((Path(d)/rel).read_text()=="changed" for rel in p.BEFORE))

    def test_fixture_reference(self):
        original = (root/"phase5/overlay/files/phase5-profile.json").read_bytes()
        self.assertEqual(original,(root/"phase7h/tests/synthetic-smoke-profile.json").read_bytes())

    @unittest.skipUnless(os.environ.get("KALICO_PARSER_SOURCE"), "provide pinned upstream config parser tree")
    def test_native_parser_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            templates = repo/"configuration"
            templates.mkdir()
            (templates/"base.cfg").write_text("[printer]\nkinematics: hybrid_corexy\nmax_velocity: 123\n")
            files = a.validate_bundle(bundle())
            files["RatOS.cfg"] = "[include RatOS/base.cfg]\n"
            files["printer.cfg"] += "[printer]\nmax_velocity: 321\n"
            cfg, seen = a.parse(repo, Path(os.environ["KALICO_PARSER_SOURCE"]), files)
            self.assertEqual(cfg.get("printer","max_velocity"),"321")
            self.assertIn("RatOS/base.cfg", seen)
            files["RatOS.cfg"] = "[include /etc/passwd]\n"
            with self.assertRaises(ValueError):
                a.parse(repo, Path(os.environ["KALICO_PARSER_SOURCE"]), files)

if __name__ == "__main__":
    unittest.main()
