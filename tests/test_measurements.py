import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import pymupdf
from test_workflow import call, ROOT, RUNNER, EXAMPLE


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = self.root / "job"
        shutil.copytree(EXAMPLE, self.job)
        self.output = self.root / "result"

    def change_draw(self, old, new):
        path = self.job / "draw.py"
        script = path.read_text(encoding="utf-8")
        self.assertIn(old, script)
        path.write_text(script.replace(old, new), encoding="utf-8")

    def build(self, passed):
        result = call(RUNNER, self.job, self.output)
        self.assertEqual(result.returncode == 0, passed, result.stderr)
        self.assertEqual(self.output.exists(), passed)
        path = self.output / "report.json" if passed else next(self.root.glob("result.failed-*.json"))
        return json.loads(path.read_text(encoding="utf-8"))

    def test_wall_thinned(self):
        self.change_draw("(152,", "(152.4,")
        row = self.build(False)["measurements"][0]
        self.assertFalse(row["passed"])
        self.assertAlmostEqual(row["actual"], 4.6)
        self.assertIn("4.6 mm，期望 5 mm", row["message"])

    def test_title_moved(self):
        self.change_draw("(86.5, -15)", "(86.5, 15)")
        row = self.build(False)["measurements"][-1]
        self.assertFalse(row["passed"])
        self.assertEqual(row["deviation"], 30)

    def test_boundary_and_source_snapshot(self):
        self.change_draw("(86.5, -15)", "(86.5, -14.99)")
        report = self.build(True)
        self.assertTrue(all(r["passed"] for r in report["measurements"]))
        data = (self.output / "spec.json").read_bytes()
        self.assertEqual(report["inputs_sha256"]["spec.json"], hashlib.sha256(data).hexdigest())

    def test_legacy_job(self):
        (self.job / "spec.json").unlink()
        self.assertEqual(self.build(True)["measurements"], [])

    def test_wrong_source_digest(self):
        path = self.job / "spec.json"
        spec = json.loads(path.read_text(encoding="utf-8"))
        spec["reference"]["file"] = "source.md"
        path.write_text(json.dumps(spec))
        self.assertIn("hash mismatch", self.build(False)["error"])

    def test_external_reference_document_is_bound_by_content(self):
        reference = self.root / "original source.txt"
        reference.write_bytes(b"reference drawing")
        pin = hashlib.sha256(reference.read_bytes()).hexdigest()
        path = self.job / "spec.json"
        spec = json.loads(path.read_bytes())
        spec["reference"]["declared_sha256"] = pin
        path.write_text(json.dumps(spec), encoding="utf-8")
        result = call(RUNNER, self.job, self.output, "--reference-document", reference)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads((self.output / "report.json").read_bytes())
        self.assertEqual(report["reference"]["verified_sha256"], pin)
        self.assertEqual(report["inputs_sha256"][report["reference"]["file"]], pin)
        reference.write_bytes(b"different source")
        dest = self.root / "wrong-source"
        result = call(RUNNER, self.job, dest, "--reference-document", reference)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("hash mismatch", result.stderr)
        self.assertFalse(dest.exists())

    def test_unresolved(self):
        path = self.job / "spec.json"
        spec = json.loads(path.read_text(encoding="utf-8"))
        spec["requirements"][0]["basis"] = "unresolved"
        path.write_text(json.dumps(spec))
        self.assertIn("待核实", self.build(False)["error"])

    def test_rotated_clip_matches_content(self):
        pdf = self.root / "ref.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page(width=240, height=120)
            page.insert_text((12, 26), "wall 5 mm")
            page.insert_text((152, 96), "other")
            page.set_rotation(90)
            doc.save(pdf)
        png = self.root / "clip.png"
        result = call(ROOT / "scripts/sheet.py", pdf, png, "--clip", 80, 0, 120, 80, "--dpi", 144)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["native_text"].strip(), "wall 5 mm")
        self.assertEqual(data["image_px"], [80, 160])
        self.assertFalse(pymupdf.Pixmap(str(png)).is_unicolor)

    def test_missing_checker_writes_diagnostic(self):
        (self.job / "check.py").unlink()
        self.assertIn("check.py", self.build(False)["error"])

    def side_projection_job(self):
        self.job = self.root / "side-projection"
        shutil.copytree(ROOT / "examples" / "side-projection", self.job)

    def test_spec_cannot_claim_verification_of_an_absent_source(self):
        spec_file = self.job / "spec.json"
        spec = json.loads(spec_file.read_bytes())
        spec["reference"]["verified_sha256"] = spec["reference"]["declared_sha256"]
        spec_file.write_text(json.dumps(spec), encoding="utf-8")
        self.assertNotIn("verified_sha256", self.build(True)["reference"])

    def test_packaged_side_projection(self):
        self.side_projection_job()
        report = self.build(True)
        self.assertTrue(all(row["passed"] for row in report["measurements"]))
        self.assertEqual(len(report["measurements"]), 44)
        self.assertNotIn("verified_sha256", report["reference"])
        self.assertEqual(report["reference"]["declared_sha256"],
                         "6c4d30a9581cbab679963e8a767649ceb506fed386bfc0c6d86d54ced7d68840")

    def test_mirror_preserves_widths_but_moves_anchors(self):
        self.side_projection_job()
        self.change_draw("75-depth, height", "depth, height")
        rows = {r["id"]: r for r in self.build(False)["measurements"]}
        self.assertTrue(all(rows[key]["passed"] for key in ("W4", "W12", "W20")))
        for key, delta in (("W12L", 15), ("W20L", 23)):
            self.assertFalse(rows[key]["passed"])
            self.assertEqual(rows[key]["deviation"], delta)
