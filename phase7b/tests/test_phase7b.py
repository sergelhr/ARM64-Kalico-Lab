import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

FILES = Path(__file__).resolve().parents[1] / "overlay/files"
def load(name):
    spec = importlib.util.spec_from_file_location(name, FILES / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
review = load("check_phase7b")
patch = load("patch_phase7b")

class OfflineProtocol(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "cli.ndjson"
        self.payload = {
            "generator":"PrusaSlicer", "generatorVersion":"2.8.0",
            "printability":"READY", "isProcessed":False, "processedForIdex":False,
            "analysisResult":{"firstMoveX":"149.783","firstMoveY":"163.627"}
        }

    def write(self, records):
        self.file.write_text("".join(json.dumps(row)+"\n" for row in records))

    def terminal(self):
        return {"result":"success", "payload":self.payload}

    def test_existing_protocol(self):
        self.write([{"result":"progress","payload":{"percentage":50}},self.terminal()])
        result = review.inspect_cli(self.file)
        self.assertEqual(result["first_move"]["firstMoveX"],149.783)
        self.assertFalse(result["print_start"])
        self.assertFalse(result["input_transformed"])

    def test_reject_error_after_success(self):
        self.write([self.terminal(), {"result":"error"}])
        with self.assertRaises(RuntimeError):
            review.inspect_cli(self.file)

    def test_reject_warnings(self):
        self.write([{"result":"warning"},self.terminal()])
        with self.assertRaises(RuntimeError):
            review.inspect_cli(self.file)

    def test_reject_duplicate_success(self):
        self.write([self.terminal(),self.terminal()])
        with self.assertRaises(RuntimeError):
            review.inspect_cli(self.file)

    def test_reject_nonready(self):
        self.payload["printability"]="NOT_SUPPORTED"
        self.write([self.terminal()])
        with self.assertRaises(RuntimeError):
            review.inspect_cli(self.file)

    def test_reject_transformed_input(self):
        self.payload["isProcessed"]=True
        self.write([self.terminal()])
        with self.assertRaises(RuntimeError):
            review.inspect_cli(self.file)

    def test_reject_nonfinite(self):
        self.payload["analysisResult"]["firstMoveX"]="nan"
        self.write([self.terminal()])
        with self.assertRaises(RuntimeError):
            review.inspect_cli(self.file)

    def test_reject_missing_success(self):
        self.write([{"result":"progress"}])
        with self.assertRaises(RuntimeError):
            review.inspect_cli(self.file)

class PatchPolicies(unittest.TestCase):
    def test_anchor_drift(self):
        with self.assertRaises(RuntimeError):
            patch.replace("missing","old","new")
        with self.assertRaises(RuntimeError):
            patch.replace("old old","old","new")

    def test_method_replacement(self):
        source = "class A:\n\tdef a(self):\n\t\treturn 1\n\n\tdef b(self):\n\t\treturn 2\n"
        result = patch.replace_method(source,"a","\tdef a(self):\n\t\treturn 3")
        namespace = {}
        exec(result,namespace)
        self.assertEqual(namespace["A"]().a(),3)
        self.assertEqual(namespace["A"]().b(),2)

    def test_hash_rejection_no_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            src = repo / "configuration/klippy"
            src.mkdir(parents=True)
            for name in patch.BEFORE:
                (src/name).write_text("wrong")
            with self.assertRaises(RuntimeError):
                patch.patch(repo)
            for name in patch.BEFORE:
                self.assertEqual((src/name).read_text(),"wrong")

if __name__ == "__main__":
    unittest.main()
