"""Replay the independent RC1 review specimens against the public delivery commands."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile
import ezdxf

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "edges": "508dfd44186edcef391e1fda4caa67c31061641789e5605586d4c28a32b318a7",
    "width": "75681f9e0b4a6d9c1f95ee6b0104e3dc70eab96e18d2a9c3d29ad31cecf58a83",
    "dims-mm": "5c9a7995a6fe34b404cb1652c1813f1dc69bfa35c726a53b1e32112d2f0496ab",
    "hatch-review": "2ec9238a997fd60df2d0bd03c67285f798ea65f83bc2aa1ff7e99e96ca8f4030",
    "pitch-review": "3e5fa0a5dbc8b7d732152746e1fc6962e7b23bd58fb7db025f3861956d85faf8",
}

def invoke(script, *args):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / script), *map(str, args)],
                          capture_output=True, text=True)

class ReleaseAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        with ZipFile(ROOT / "tests/rc1_cases.zip") as archive:
            archive.extractall(cls.folder)

    def test_frozen_engineering_drawings(self):
        specimens = {
            "edges": {"clean": [], "direct": ["exclude"], "hidden": ["keep"], "in_block": ["exclude"]},
            "width": {"clean": [], "forward": ["w"], "reverse": ["w"]},
            "dims-mm": {"clean": [], "hidden": ["radius", "angle"], "detached": ["angle"], "short_arcs": ["angle"]},
            "hatch-review": {"example": [], "crosshatch": ["triangular-hatch"],
                             "crosshatch_labeled_ansi31": ["triangular-hatch"]},
            "pitch-review": {"clean": [], "outside": ["C-BORES"], "control": ["C-BORES"]},
        }
        for group, cases in specimens.items():
            job = self.folder / group
            for name, failed in cases.items():
                with self.subTest(group=group, drawing=name):
                    out = job / (name + ".report.json")
                    drawing = job / (name + ".dxf")
                    extra = ["--document", job / "design.txt"] if (job / "design.txt").exists() else []
                    p = invoke("deliver.py", "--source", job/"order.json", "--baseline", job/"baseline.json",
                               "--baseline-sha256", PINS[group], "--bindings", job/"bindings.json",
                               "--output", out, *extra, drawing)
                    report = json.loads(out.read_bytes())
                    self.assertEqual(p.returncode, 1 if failed else 0, report)
                    self.assertEqual(report["status"], "FAILED" if failed else "BASELINE_CHECKS_PASSED")
                    self.assertEqual(report["drawing"]["sha256"], hashlib.sha256(drawing.read_bytes()).hexdigest())
                    self.assertEqual([c["id"] for c in report["drawing"]["local_checks"] if c["status"] != "PASS"], failed)

    def test_plate_dimensions(self):
        job = self.folder / "misc"
        for name, field in [("plate", None), ("error", "spacing"), ("long_plate", "length")]:
            with self.subTest(name=name):
                p = invoke("plate.py", "check", job/"plate.json", job/(name+".dxf"), "--tolerance", ".01")
                self.assertEqual(p.returncode, 1 if field else 0, p.stdout)
                if field:
                    self.assertIn(field, p.stderr)

    def test_missing_views(self):
        front = {"FRONT-ROOF"} | {f"FV{i:02}" for i in range(1, 14) if i != 3}
        front.update(f"FH{i:02}" for i in range(1, 9))
        plan = {"PLAN-STEP"} | {f"PV{i:02}" for i in range(1, 17) if i != 12}
        for view, missing in [("front", front), ("plan", plan), ("both", front | plan)]:
            with self.subTest(view=view):
                job = self.folder / ("job-"+view)
                shutil.copytree(ROOT/"examples/side-projection", job)
                shutil.copyfile(self.folder/("projection-"+view)/"drawing.dxf", job/"candidate.dxf")
                (job/"draw.py").write_text("import shutil, sys\nshutil.copyfile('candidate.dxf', sys.argv[1])\n")
                output = self.folder / ("result-"+view)
                p = invoke("draft.py", job, output)
                self.assertEqual(p.returncode, 1)
                report = json.loads(next(self.folder.glob(output.name+".failed-*.json")).read_bytes())
                self.assertEqual({m["id"] for m in report["measurements"] if not m["passed"]}, missing)

    def test_one_missing_plan_edge(self):
        job = self.folder / "one-missing-edge"
        shutil.copytree(ROOT / "examples/side-projection", job)
        candidate = job / "candidate.dxf"
        subprocess.run([sys.executable, str(job / "draw.py"), str(candidate)], check=True)
        doc = ezdxf.readfile(candidate)
        model = doc.modelspace()
        expected = {(53, -40), (53, -77)}
        edge, = [e for e in model.query('LINE[layer=="VIEWS"]')
                 if {tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]} == expected]
        model.delete_entity(edge)
        doc.saveas(candidate)
        (job / "draw.py").write_text("import shutil, sys\nshutil.copyfile('candidate.dxf', sys.argv[1])\n")
        output = self.folder / "without-37mm-edge"
        result = invoke("draft.py", job, output)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(output.exists())
        report = json.loads(next(self.folder.glob(output.name + ".failed-*.json")).read_bytes())
        self.assertEqual(len(report["measurements"]), 44)
        failed, = [m for m in report["measurements"] if not m["passed"]]
        self.assertEqual(failed["id"], "PV03")
        self.assertEqual(set(map(tuple, failed["expected_endpoints"])), expected)

    def test_early_validation_and_order_evidence(self):
        folder = self.folder / "misc"
        for name, args in [("plate.py", ["dxf", folder/"plate.json", folder/"bad.dwg"]),
                           ("draw_from_order.py", ["--source", ROOT/"assets/rounded-mount/order.json",
                                                   "--output", folder/"bad.step"])]:
            with self.subTest(script=name):
                self.assertNotEqual(invoke(name, *args).returncode, 0)
                self.assertFalse(args[-1].exists())
        order = json.loads((ROOT/"assets/engineering-example/order.json").read_bytes())
        del order["requirements"][0]["checks"][0]["diameter"]
        bad = folder/"bad.json"
        bad.write_text(json.dumps(order))
        for kind in ("baseline","bindings"):
            p = invoke("prepare_order.py", "--source", bad, "--emit", kind, "--output", folder/(kind+".json"))
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("hole-pattern", p.stderr)
            self.assertIn("diameter", p.stderr)
        out = self.folder / "ordinary-order"
        self.assertEqual(invoke("draft.py", ROOT/"assets/rounded-mount/order.json", out).returncode, 0)
        rows = json.loads((out/"report.json").read_bytes())["measurements"]
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r["status"] == "PASS" and r["detail"] for r in rows))
