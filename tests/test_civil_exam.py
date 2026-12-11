"""Verify the public entry points for the civil exam examples."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from test_workflow import call, ROOT, RUNNER


class CivilExam(unittest.TestCase):
    def test_assembled_sheet_and_input_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            frame, view, sheet = [work / key for key in ("frame", "view", "sheet")]
            for example, dest in [("exam-frame", frame), ("side-projection", view)]:
                command = call(RUNNER, ROOT / "examples" / example, dest)
                self.assertEqual(command.returncode, 0, command.stderr)
            script = ROOT / "examples/assemble_exam.py"
            command = call(script, frame, view, sheet)
            self.assertEqual(command.returncode, 0, command.stderr)
            report = json.loads((sheet / "report.json").read_bytes())
            self.assertEqual(report["placement"]["section_boundary_links"], 8)
            self.assertTrue(report["placement"]["title_clear"])
            self.assertEqual(report["review_status"], "REVIEW_REQUIRED")
            self.assertNotIn("verified_sha256", report["reference"])
            self.assertEqual(report["drawing_sha256"], hashlib.sha256((sheet / "drawing.dxf").read_bytes()).hexdigest())
            (frame / "drawing.dxf").write_bytes((view / "drawing.dxf").read_bytes())
            command = call(script, frame, view, work / "mixed")
            self.assertNotEqual(command.returncode, 0)
            self.assertFalse((work / "mixed").exists())

    def test_four_window_positions(self):
        job = ROOT / "examples/exam-windows"
        pin = "bb9549435d3fced1ab17b7b3b1924e8da37f98ec9a4c220503945fbf4b8db551"
        with tempfile.TemporaryDirectory() as tmp:
            for source, expected_matches in [("order", 4), ("order-shifted", 3)]:
                dest = Path(tmp) / source
                command = call(RUNNER, job / (source + ".json"), dest, "--openings", job / "register.json",
                               "--openings-sha256", pin, "--opening-image", job / "source.png")
                valid = expected_matches == 4
                self.assertEqual(command.returncode, 0 if valid else 1, command.stderr)
                self.assertEqual(dest.exists(), valid)
                path = dest / "report.json" if valid else next(dest.parent.glob(source + ".failed-*.json"))
                data = json.loads(path.read_bytes())["opening_review"]["categories"]["window"]
                self.assertEqual(data["matched"], expected_matches)
                if not valid:
                    self.assertEqual([item["id"] for item in data["openings"] if item["status"] == "MISSING"], ["W2"])
                    self.assertEqual(len(data["unexpected"]), 1)
