"""合成 VASP 输出与内存调度器，不调用真实 Slurm。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "skills/vasp-workflow/scripts"))
from relay import tick, inspect_run, params

POS = "Li\n1\n3 0 0\n0 3 0\n0 0 3\nLi\n1\nDirect\n0 0 0\n"
XML = """<modeling><calculation><scstep/><energy><i name="e_fr_energy">-1</i></energy>
<structure><varray name="positions"><v>0.1 0 0</v></varray></structure>
<varray name="forces"><v>.002 0 0</v></varray></calculation></modeling>"""
OUT = """NIONS = 1
aborting loop because EDIFF is reached
POSITION TOTAL-FORCE
--------
0 0 0 .002 0 0
reached required accuracy
General timing and accounting
"""


class Relay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root/"runs").mkdir()
        for name in ("relax", "dos"):
            src = self.root/name
            src.mkdir()
            for f in ("run.sh","POTCAR","KPOINTS"):
                (src/f).write_text("dummy")
            (src/"INCAR").write_text("NSW=0" if name=="dos" else
                "NSW=20\nIBRION=2\nISIF=2\nEDIFFG=-0.01\nNELM=2")
            (src/"POSCAR").write_text(POS)
        self.cfg = dict(budget=4, cores=2, minutes=60, retries=1,
            tasks=[dict(dir="relax",kind="relax",force=.01),
                   dict(dir="dos",kind="static",inherit=True)])
        self.db = dict(index=0,jobs=[])
        self.state = "COMPLETED"
        self.queue = ""
        self.count = 0
        self.run_tick()
        self.first = self.root/"runs/0001"
        self.second = self.root/"runs/0002"
        self.outputs(self.first)

    def outputs(self, folder):
        (folder/"OUTCAR").write_text(OUT)
        (folder/"vasprun.xml").write_text(XML)
        (folder/"CONTCAR").write_text(POS[:-6]+"0.1 0 0\n")

    def fake(self, folder, cmd, *args):
        if cmd == "sbatch":
            self.assertIn("--hold", args)
            self.count += 1
            return str(self.count)
        if cmd == "scontrol":
            if args[0] == "release":
                self.assertEqual(self.db["jobs"][-1]["phase"],"held")
                return ""
            return f"JobId={self.count} WorkDir={folder} JobState=PENDING NumCPUs=2 TimeLimit=01:00:00"
        if cmd == "squeue":
            return self.queue
        self.assertEqual(cmd, "sacct")
        return f"{self.count}|{self.state}|0:0|{folder}" if self.state else ""

    def run_tick(self):
        return tick(self.root,self.cfg,self.db,lambda:None,self.fake)

    def test_chain(self):
        self.run_tick()
        self.assertEqual((self.second/"POSCAR").read_text(),(self.first/"CONTCAR").read_text())
        self.outputs(self.second)
        self.assertEqual(self.run_tick(),"完成")
        self.assertEqual(self.run_tick(),"完成")
        self.assertEqual(self.count,2)

    def test_wait(self):
        self.queue="1 RUNNING"
        self.run_tick()
        self.queue=self.state=""
        self.run_tick()
        self.assertEqual(self.count,1)

    def test_lost_response(self):
        self.db["jobs"][0]["phase"]="intent"
        with self.assertRaises(ValueError):
            self.run_tick()
        self.assertEqual(self.count,1)

    def test_timeout(self):
        self.state="TIMEOUT"
        self.run_tick()
        self.assertEqual(self.db["jobs"][-1]["action"],"resume")
        self.assertNotEqual((self.first/"POSCAR").read_text(),(self.second/"POSCAR").read_text())

    def test_node_fail_limit(self):
        self.state="NODE_FAIL"
        self.run_tick()
        with self.assertRaisesRegex(ValueError,"重试"):
            self.run_tick()

    def test_nelm(self):
        (self.first/"vasprun.xml").write_text(XML.replace("<scstep/>","<scstep/>"*2))
        (self.first/"OUTCAR").write_text(OUT.replace("EDIFF","missing"))
        self.run_tick()
        self.assertEqual(params(self.second)["NELM"],"4")
        self.assertEqual(params(self.first)["NELM"],"2")

    def test_budget(self):
        self.cfg["budget"]=3
        with self.assertRaisesRegex(ValueError,"预算"):
            self.run_tick()

    def test_bad_geometry(self):
        (self.first/"CONTCAR").write_text(POS)
        with self.assertRaisesRegex(ValueError,"末个完整"):
            self.run_tick()

    def test_changed_input(self):
        (self.first/"INCAR").write_text("NSW=1")
        with self.assertRaisesRegex(ValueError,"变更"):
            self.run_tick()
