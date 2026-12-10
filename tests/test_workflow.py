import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import ezdxf
import pymupdf


ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "draft.py"
EXAMPLE = ROOT / "examples" / "section"


def call(script, *args):
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, encoding="utf-8",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.output = cls.root / "section"
        built = call(RUNNER, EXAMPLE, cls.output)
        if built.returncode:
            raise RuntimeError(built.stderr)

    def test_real_section_and_visible_preview(self):
        report = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["modelspace"], {"LINE": 42, "HATCH": 1, "TEXT": 1})
        pix = pymupdf.Pixmap(str(self.output / "preview.png"))
        self.assertFalse(pix.is_unicolor)
        self.assertIn("工程字", report["preview_fonts"])
        self.assertEqual(report["drawing_sha256"], hashlib.sha256((self.output / "drawing.dxf").read_bytes()).hexdigest())

    def test_shifted_jamb_same_entity_count(self):
        doc = ezdxf.readfile(self.output / "drawing.dxf")
        jamb, = [e for e in doc.modelspace().query('LINE[layer=="看线"]')
                 if e.dxf.start.x == e.dxf.end.x == 16]
        jamb.translate(1, 0, 0)
        changed = self.root / "shifted-jamb.dxf"
        doc.saveas(changed)
        result = call(EXAMPLE / "check.py", changed)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Visible jamb", result.stderr)

    def test_edit_title_and_reopen(self):
        doc = ezdxf.readfile(self.output / "drawing.dxf")
        label, = doc.modelspace().query("TEXT")
        label.dxf.text = "剖面复核"
        changed = self.root / "new-title.dxf"
        doc.saveas(changed)
        reloaded = ezdxf.readfile(changed)
        self.assertEqual(reloaded.modelspace().query("TEXT").first.dxf.text, "剖面复核")
        self.assertEqual(len(reloaded.modelspace().query("LINE")), 42)

    def test_outline_disagrees_with_saved_hatch(self):
        doc = ezdxf.readfile(self.output / "drawing.dxf")
        doc.modelspace().query('LINE[layer=="轮廓线"]').first.translate(0.1, 0, 0)
        changed = self.root / "detached-outline.dxf"
        doc.saveas(changed)
        result = call(EXAMPLE / "check.py", changed)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("saved hatch boundary", result.stderr)

    def test_empty_or_raster_only_model_rejected(self):
        job = self.root / "image-job"
        job.mkdir()
        (job / "check.py").write_text("print('geometry will be checked by the runner')", encoding="utf-8")
        source = """import ezdxf, sys
d = ezdxf.new('R2013')
im = d.add_image_def(filename='reference.png', size_in_pixel=(100,100))
d.modelspace().add_image(im, insert=(0,0), size_in_units=(50,50))
d.saveas(sys.argv[1])
"""
        (job / "draw.py").write_text(source, encoding="utf-8")
        dest = self.root / "image-output"
        result = call(RUNNER, job, dest)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(dest.exists())

    def test_failed_check_publishes_no_result(self):
        job = self.root / "broken-job"
        shutil.copytree(EXAMPLE, job)
        (job / "check.py").write_text("raise SystemExit(1)", encoding="utf-8")
        dest = self.root / "failed"
        result = call(RUNNER, job, dest)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("check.py exited", result.stderr)
        self.assertFalse(dest.exists())

    def test_protect_previous_result(self):
        before = (self.output / "drawing.dxf").read_bytes()
        result = call(RUNNER, EXAMPLE, self.output)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(before, (self.output / "drawing.dxf").read_bytes())

    def test_whole_rotated_pdf_page(self):
        pdf = self.root / "orientation.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page(width=240, height=120)
            page.insert_text((15, 26), "hole -7.5 mm")
            page.set_rotation(90)
            doc.save(pdf)
        png = self.root / "rotated.png"
        proc = call(ROOT / "scripts" / "sheet.py", pdf, png, "--dpi", 72)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        info = json.loads(proc.stdout)
        self.assertEqual(info["image_px"], [120, 240])
        self.assertEqual(info["rotation_deg"], 90)
        self.assertIn("-7.5 mm", info["native_text"])


if __name__ == "__main__":
    unittest.main()
