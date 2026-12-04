"""Reopen mutated files through the same delivery CLI as an intact profile order."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import ezdxf
from ezdxf.math import Vec3
from ezdxf.xclip import XClip

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from draw_from_order import generate
from engineering_features import hole_group
from planar_drawing import simple_profile
from prepare_order import prepare


def change(d, case):
    model = d.modelspace()
    outline = model.query("LWPOLYLINE").first
    hole = model.query("CIRCLE").first
    width = model.query('DIMENSION[layer=="DIM_WIDTH"]').first
    pitch = model.query('DIMENSION[layer=="DIM_PITCH"]').first
    block = d.blocks.get(width.dxf.geometry)
    if case == "valid reverse winding":
        outline.set_points(list(reversed(outline.get_points())))
    elif case == "notch":
        pts = outline.get_points()
        pts[3] = (59, 35, 0, 0, 0)
        outline.set_points(pts)
    elif case == "open contour":
        outline.closed = False
    elif case == "bulge":
        pts = outline.get_points()
        pts[2] = (80, 35, 0, 0, .1)
        outline.set_points(pts)
    elif case == "wrong hole":
        hole.dxf.center += Vec3(1, 0, 0)
    elif case == "missing hole":
        model.delete_entity(hole)
    elif case == "nonplot profile":
        d.layers.get("PROFILE").dxf.plot = 0
    elif case == "extra line on 0":
        model.add_line((32, 1), (32, 49))
    elif case == "extra block bore":
        child = d.blocks.new("Extra")
        child.add_circle((1, 2), 4, dxfattribs={"layer": "BORES"})
        model.add_blockref(child.name, (39, 18))
    elif case == "swapped labels":
        other = d.blocks.get(pitch.dxf.geometry)
        a = block.query("MTEXT").first
        b = other.query("MTEXT").first
        a.dxf.insert, b.dxf.insert = b.dxf.insert, a.dxf.insert
        width.dxf.text_midpoint, pitch.dxf.text_midpoint = pitch.dxf.text_midpoint, width.dxf.text_midpoint
    elif case == "manual override":
        width.dxf.text = "80"
    elif case == "stale displayed number":
        block.query("MTEXT").first.text = "88"
    elif case == "missing extension":
        block.delete_entity(block.query("LINE").first)
    elif case == "missing arrow":
        block.delete_entity(block.query("INSERT").first)
    elif case == "truncated dimension line":
        block.query("LINE").last.dxf.end = (4, -18)
    elif case == "wrong diameter callout":
        diameter = model.query('DIMENSION[layer=="DIM_D1"]').first
        diameter.dxf.defpoint4 += Vec3(1, 1, 0)
    elif case == "wrong units":
        d.units = 1
    else:
        raise ValueError(case)


class PlanarOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.source = ROOT / "assets/notched-profile/order.json"
        cls.doc = cls.source.with_name("profile-spec.txt")
        cls.good = cls.work / "original.dxf"
        generate(cls.source, cls.good)
        base, bindings = prepare(cls.source, cls.doc, cls.source.with_name("structure.json"))
        cls.base = cls.work / "baseline.json"
        cls.bindings = cls.work / "bindings.json"
        cls.base.write_text(json.dumps(base))
        cls.bindings.write_text(json.dumps(bindings))
        cls.pin = hashlib.sha256(cls.base.read_bytes()).hexdigest()

    def deliver(self, file):
        report = file.with_suffix(".json")
        p = subprocess.run([sys.executable, str(ROOT/"scripts/deliver.py"), "--source", str(self.source),
                            "--document", str(self.doc), "--baseline", str(self.base),
                            "--baseline-sha256", self.pin, "--bindings", str(self.bindings),
                            "--output", str(report), str(file)], capture_output=True, text=True)
        return p.returncode, json.loads(report.read_text())

    def test_saved_faults(self):
        expected = {
            "notch": "C-OUT", "open contour": "C-OUT", "bulge": "C-OUT",
            "wrong hole": "C-HOLE", "missing hole": "C-HOLE", "extra block bore": "C-HOLE",
            "nonplot profile": "PLOTTABLE_LAYERS", "extra line on 0": "MODELSPACE_INVENTORY",
            "swapped labels": "C-WIDTH", "manual override": "C-WIDTH",
            "stale displayed number": "C-WIDTH", "missing extension": "C-WIDTH",
            "missing arrow": "C-WIDTH", "truncated dimension line": "C-WIDTH",
            "wrong diameter callout": "C-D1", "wrong units": "UNITS",
        }
        self.assertEqual(self.deliver(self.good)[0], 0)
        for case in ["valid reverse winding", *expected]:
            with self.subTest(case=case):
                d = ezdxf.readfile(self.good)
                change(d, case)
                file = self.work / (case + ".dxf")
                d.saveas(file)
                code, report = self.deliver(file)
                self.assertEqual(code, 1 if case in expected else 0, report)
                if case in expected:
                    drawing = report["drawing"]
                    failures = {r["id"] for r in drawing["local_checks"] + drawing["checks"]
                                if r["status"] == "FAIL"}
                    self.assertIn(expected[case], failures)
                    if case == "swapped labels":
                        self.assertIn("C-PITCH", failures)
                    if case == "extra block bore":
                        row = next(c for c in drawing["local_checks"] if c["id"] == "C-HOLE")
                        self.assertEqual(row["detail"]["unexpected"][0]["center"], [40, 20])

    def test_contradictory_order_publishes_no_file(self):
        order = json.loads(self.source.read_bytes())
        order["requirements"][2]["checks"][0]["measurement"] = 81
        source, out = self.work/"wrong.json", self.work/"wrong.dxf"
        source.write_text(json.dumps(order))
        with self.assertRaises(ValueError):
            generate(source, out)
        self.assertFalse(out.exists())

    def test_complete_scope_survives_default_preparation(self):
        from deliver import source_rows
        base, _ = prepare(self.source, self.doc)
        self.assertEqual(base["structure"]["modelspace_inventory"]["bores"], {"CIRCLE": 2})
        del base["structure"]["modelspace_inventory"]
        with self.assertRaisesRegex(ValueError, "Missing complete-modelspace"):
            source_rows(self.source.read_bytes(), base)

    def test_invalid_profiles(self):
        for pts in [[(0, 0), (2, 2), (0, 2), (2, 0)], [(0, 0), (3, 0), (2, 0), (0, 2)],
                    [(0, 0), (0, 1), (0, 2)], [(0, 0), (2, 0), (1, .0005), (0, 2)]]:
            with self.assertRaises(ValueError):
                simple_profile(pts, .001)

    def test_block_array_inherited_layer_rotation_and_base(self):
        d = ezdxf.new()
        d.layers.new("BORE")
        b = d.blocks.new("Leaf", base_point=(1, 1))
        b.add_circle((3, 1), 1)
        parent = d.blocks.new("Outer")
        parent.add_blockref("Leaf", (4, 0), dxfattribs={"xscale": 2, "yscale": 2, "rotation": 90})
        ins = d.modelspace().add_blockref("Outer", (10, 10), dxfattribs={
            "layer": "BORE", "rotation": 90, "column_count": 2, "column_spacing": 10})
        rule = {"layer": "BORE", "diameter": 4, "centers": [[6, 14], [6, 24]]}
        self.assertEqual(hole_group(d, rule, .001)[0], "PASS")
        ins.dxf.invisible = 1
        self.assertEqual(hole_group(d, rule, .001)[0], "FAIL")
        ins.dxf.invisible = 0
        XClip(ins).set_block_clipping_path([(0, 0), (2, 2)])
        self.assertEqual(hole_group(d, rule, .001)[0], "NOT_TESTED")
        XClip(ins).disable_clipping()
        ins.dxf.xscale = 3
        self.assertEqual(hole_group(d, rule, .001)[0], "NOT_TESTED")
