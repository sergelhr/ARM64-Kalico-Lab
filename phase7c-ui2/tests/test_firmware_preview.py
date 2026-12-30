from pathlib import Path
import importlib.util
import tempfile
import unittest

spec=importlib.util.spec_from_file_location("patch",Path(__file__).resolve().parents[1]/"patch_firmware_preview.py")
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

class Policies(unittest.TestCase):
    def test_hash_rejection_no_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for f in {**p.UI1,**p.BEFORE}:
                dest=root/f;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text("changed")
            with self.assertRaises(RuntimeError):p.patch(root)
            self.assertTrue(all((root/f).read_text()=="changed" for f in {**p.UI1,**p.BEFORE}))
    def test_review_uses_parent_next(self):
        self.assertIn("onClick: props.nextScreen",p.BOARD_REVIEW)
        self.assertIn("disabled: !canReview",p.BOARD_REVIEW)
        self.assertIn("const canReview = board != null || optionalToolboard;",p.BOARD_REVIEW)
        self.assertIn("Firmware version: not verified",p.BOARD_REVIEW)
    def test_no_firmware_side_effect(self):
        for forbidden in ("trpc.","boardVersion.useQuery","flashViaPath","dfuFlash","fetch(","compile.useMutation"):
            self.assertNotIn(forbidden,p.BOARD_REVIEW)
    def test_review_can_use_undetected_board(self):
        self.assertNotIn("detected",p.BOARD_REVIEW.split("const canReview =",1)[1].split(";",1)[0])
        self.assertIn("Continue without firmware validation",p.BOARD_REVIEW)
    def test_changed_anchor_rejected(self):
        with self.assertRaises(RuntimeError):p.board_steps("upstream changed")

if __name__=="__main__":
    unittest.main()
