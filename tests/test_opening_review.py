import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import ezdxf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from opening_review import match_points, read_register, review

SAMPLE = ROOT / "assets/opening-review"
PIN = "66ed1f003e8fb7e6bef51f320ade20c1584601cad93476daa91998f7f9a9e63d"


class OpeningReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.register = read_register(SAMPLE/"register.json", PIN, SAMPLE/"plan.png")
        self.doc = ezdxf.new()
        self.doc.units = 4
        for layer in ("door", "Window"):
            self.doc.layers.new(layer)

    def add_marker(self, layer, point):
        return self.doc.modelspace().add_circle(point, .75, dxfattribs={"layer": layer})

    def cli(self, order=SAMPLE/"order.json", *options):
        out = self.tmp/"out"
        return subprocess.run([sys.executable, str(ROOT/"scripts/draft.py"), str(order), str(out),
                               *map(str, options)], capture_output=True, text=True)

    def test_public_entry_and_evidence(self):
        p = self.cli(SAMPLE/"order.json", "--openings", SAMPLE/"register.json",
                     "--openings-sha256", PIN, "--opening-image", SAMPLE/"plan.png")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = self.tmp/"out"
        report = json.loads((out/"report.json").read_bytes())
        audit = report["opening_review"]
        self.assertFalse(report["engineering_release"])
        self.assertEqual(audit["register_sha256"], PIN)
        self.assertEqual(audit["drawing_sha256"], hashlib.sha256((out/"drawing.dxf").read_bytes()).hexdigest())
        self.assertEqual(audit["categories"]["window"]["matched"], 2)
        for row in audit["categories"]["window"]["openings"]:
            self.assertEqual(row["pixel"], row["marker"]["pixel"])
            self.assertTrue(row["marker"]["handle"])

    def test_legacy_order_without_marker_layers(self):
        p = self.cli(ROOT/"assets/rounded-mount/order.json")
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads((self.tmp/"out/report.json").read_bytes())
        self.assertEqual(report["opening_review"]["status"], "NOT_REQUESTED")
        self.assertEqual(len(report["measurements"]), 8)

    def test_equal_counts_wrong_location_blocks_publication(self):
        order = json.loads((SAMPLE/"order.json").read_bytes())
        order["requirements"][1]["checks"][0]["centers"][0][0] += 10
        path = self.tmp/"wrong.json"
        path.write_text(json.dumps(order))
        p = self.cli(path, "--openings", SAMPLE/"register.json",
                     "--opening-image", SAMPLE/"plan.png", "--openings-sha256", PIN)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertFalse((self.tmp/"out").exists())
        report = json.loads(next(self.tmp.glob("out.failed-*.json")).read_bytes())
        self.assertTrue(all(row["status"] == "PASS" for row in report["measurements"]))
        audit = report["opening_review"]
        self.assertEqual(audit["status"], "FAILED")
        windows = audit["categories"]["window"]
        self.assertEqual((windows["expected"], windows["actual"], windows["matched"]), (2,2,1))
        self.assertEqual(windows["openings"][0]["status"], "MISSING")
        self.assertEqual(len(windows["unexpected"]), 1)

    def test_reject_partial_contract_and_changed_source(self):
        p = self.cli(SAMPLE/"order.json", "--openings", SAMPLE/"register.json")
        self.assertEqual(p.returncode, 2)
        self.assertFalse((self.tmp/"out").exists())
        with self.assertRaisesRegex(ValueError, "register SHA-256"):
            read_register(SAMPLE/"register.json", "0"*64, SAMPLE/"plan.png")
        with self.assertRaisesRegex(ValueError, "image SHA-256"):
            read_register(SAMPLE/"register.json", PIN, SAMPLE/"order.json")

    def test_reject_broken_register_and_wrong_units(self):
        for updates in ({"units_per_pixel": 0}, {"origin": [False, 0]}, {"layers":{"door":"A","window":"a"}},
                        {"openings": [self.register["openings"][0]]*2}, {"pending_review":[None]},
                        {"openings":[dict(id="X", kind="window", pixel=[99999, 0])]}):
            with self.subTest(updates=updates):
                path = self.tmp/"register.json"
                path.write_text(json.dumps({**self.register, **updates}))
                with self.assertRaises(ValueError):
                    read_register(path, hashlib.sha256(path.read_bytes()).hexdigest(), SAMPLE/"plan.png")
        self.doc.units = 0
        with self.assertRaisesRegex(ValueError,"units"):
            review(self.doc, self.register)

    def test_wrong_kind_hidden_and_missing_markers(self):
        self.add_marker("Window", (42,55))
        self.add_marker("Window", (27,69)).dxf.invisible = 1
        self.add_marker("Window", (52,69))
        result = review(self.doc,self.register)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["categories"]["window"]["matched"],1)
        extra = result["categories"]["window"]["unexpected"]
        self.assertEqual(len(extra),2)
        self.assertTrue(any(not x["visible"] for x in extra))
        self.assertEqual(result["categories"]["door"]["openings"][0]["status"], "MISSING")

    def test_block_markers_unknown_geometry_and_pending_notes(self):
        block = self.doc.blocks.new("marker")
        block.add_circle((0,0), .75)
        self.doc.modelspace().add_blockref("marker", (42,55), dxfattribs={"layer":"door"})
        self.add_marker("Window", (27,69))
        self.add_marker("Window", (52,69))
        self.assertEqual(review(self.doc,self.register)["status"], "PASSED")
        register = copy.deepcopy(self.register)
        register["pending_review"].append("Confirm the obscured basement opening")
        self.assertEqual(review(self.doc,register)["status"], "REVIEW_REQUIRED")
        self.doc.modelspace().add_line((0,0), (2,3), dxfattribs={"layer":"Window"})
        self.assertEqual(review(self.doc,self.register)["status"], "REVIEW_REQUIRED")

    def test_one_to_one_and_boundary(self):
        expected = [{"pixel":[1,0]}, {"pixel":[0,0]}]
        markers = [{"pixel":[.5,0],"visible":True},{"pixel":[2,0],"visible":True}]
        self.assertEqual(match_points(expected,markers,1), {0:1,1:0})
        self.assertEqual(len(match_points(expected,markers,.99)),1)
        self.assertEqual(len(match_points(expected,markers[:1],1)),1)
