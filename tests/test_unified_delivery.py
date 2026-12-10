"""Exercise both producers against the independently pinned fixture baseline."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from test_workflow import call, ROOT, RUNNER


FIXTURE = ROOT / "assets" / "engineering-example"


class UnifiedDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "result"
        self.order = FIXTURE / "order.json"
        self.contract = ["--baseline", FIXTURE / "baseline.json", "--baseline-sha256",
                         (FIXTURE / "pin.txt").read_text().strip(), "--bindings",
                         FIXTURE / "bindings.json", "--document", FIXTURE / "design.txt"]

    def reference_job(self, first_x):
        job = self.root / "reference"
        job.mkdir()
        # A second producer draws directly from design.txt, without the order generator.
        draw = """import sys
import ezdxf
doc = ezdxf.new(units=4)
doc.layers.new("FIXTURE_HOLES")
doc.layers.new("SECTION_HATCH")
model = doc.modelspace()
for point in [(FIRST_X, 11), (32, 18), (53, 9)]:
    model.add_circle(point, 3.2, dxfattribs={"layer": "FIXTURE_HOLES"})
hatch = model.add_hatch(dxfattribs={"layer": "SECTION_HATCH"})
hatch.set_pattern_fill("ANSI31")
hatch.paths.add_polyline_path([(63, 5), (80, 5), (73, 17)], is_closed=True)
doc.saveas(sys.argv[1])
"""
        (job / "draw.py").write_text(draw.replace("FIRST_X", str(first_x)), encoding="utf-8")
        (job / "check.py").write_text(
            'import sys, ezdxf\nassert len(ezdxf.readfile(sys.argv[1]).modelspace().query("CIRCLE")) == 3',
            encoding="utf-8")
        return job

    def check_pass(self, job, *options):
        result = call(RUNNER, job, self.output, *self.contract, *options)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        evidence = report["engineering"]
        self.assertEqual(evidence["status"], "BASELINE_CHECKS_PASSED")
        self.assertEqual([row["id"] for row in evidence["requirements"]], ["H01", "H02"])
        self.assertFalse(evidence["engineering_release"])
        self.assertEqual(evidence["drawing"]["sha256"],
                         hashlib.sha256((self.output / "drawing.dxf").read_bytes()).hexdigest())
        self.assertEqual(evidence["drawing"]["file"], "drawing.dxf")
        self.assertTrue((self.output / "preview.png").is_file())

    def test_order_and_baseline(self):
        self.check_pass(self.order)

    def test_custom_fixture_and_same_baseline(self):
        self.check_pass(self.reference_job(7), "--source", self.order)

    def test_baseline_rejects_displaced_hole_after_custom_check_passes(self):
        job = self.reference_job(8)
        result = call(RUNNER, job, self.output, "--source", self.order, *self.contract)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())
        failure, = self.root.glob("result.failed-*.json")
        report = json.loads(failure.read_text(encoding="utf-8"))
        self.assertEqual(report["engineering"]["status"], "FAILED")
        self.assertEqual(report["engineering"]["drawing"]["sha256"], report["drawing_sha256"])

    def test_incomplete_contract_cannot_fall_back_to_preview(self):
        result = call(RUNNER, self.order, self.output, "--bindings", FIXTURE / "bindings.json")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())
