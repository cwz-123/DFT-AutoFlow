import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "skills/vasp-workflow/scripts"))
from audit import scan, manifest

FRAME = """ Iteration 1( 1)
 aborting loop because EDIFF is reached
 POSITION    TOTAL-FORCE (eV/Angst)
 --------------------
 0 0 0 .003 .004 0
 1 0 0 0 0 .002
"""
END = "reached required accuracy\nGeneral timing and accounting informations\n"


class TestRelax(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "CONTCAR").write_text("synthetic placeholder")

    def run_case(self, body=FRAME + END, state="COMPLETED", code="0:0"):
        (self.root / "OUTCAR").write_text("NIONS = 2\n" + body)
        return scan(self.root, state, .01, code)

    def test_complete(self):
        result = self.run_case(FRAME*2 + END)
        self.assertEqual(result["decision"], "CHECK_STRUCTURE")
        self.assertEqual(result["frames"], 2)
        self.assertAlmostEqual(result["fmax_eV_A"], .005)

    def test_scheduler(self):
        self.assertEqual(self.run_case(state="PENDING")["decision"], "WAIT")
        for state, code in [("TIMEOUT", "0:0"), ("UNKNOWN", ""), ("COMPLETED", "1:0")]:
            self.assertEqual(self.run_case(state=state, code=code)["decision"], "REVIEW")

    def test_reject(self):
        for body in [FRAME, FRAME[:-10], FRAME.replace("EDIFF", "?")+FRAME+END,
                     FRAME.replace(".003", "nan")+END, FRAME.replace(".004", ".04")+END]:
            with self.subTest(body=body):
                self.assertEqual(self.run_case(body)["decision"], "REVIEW")

    def test_input_change(self):
        with self.assertRaises(ValueError):
            manifest(self.root)
        for name in ("POSCAR", "INCAR", "POTCAR", "KPOINTS", "run.sh"):
            (self.root / name).write_text("dummy")
        old = manifest(self.root)
        (self.root / "INCAR").write_text("changed")
        self.assertNotEqual(old, manifest(self.root))
