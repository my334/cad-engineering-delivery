"""Equivalent encodings, unsupported geometry, and boundary controls for the RC2 changes."""
from pathlib import Path
import sys
import unittest

import ezdxf
from ezdxf.xclip import XClip

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from engineering_features import hatch_polygon
from features import shared_span, view_edge
from measurements import evaluate


class EncodingControls(unittest.TestCase):
    def test_rotated_scaled_pattern_and_drawing_units(self):
        for measurement in (0, 1):
            d = ezdxf.new()
            d.header["$MEASUREMENT"] = measurement
            d.layers.new("M")
            h = d.modelspace().add_hatch(dxfattribs={"layer": "M"})
            points = [(0,0), (10,0), (3,12)]
            h.paths.add_polyline_path(points, is_closed=True)
            h.set_pattern_fill("ANSI31", scale=2.75, angle=23)
            rule = dict(layer="m", vertices=points, pattern="ANSI31")
            self.assertEqual(hatch_polygon(d, rule, .00001)[0], "PASS")
            h.pattern.lines[0].offset *= 2
            self.assertEqual(hatch_polygon(d, rule, .00001)[0], "FAIL")

    def test_nested_block_transform_array_and_clip(self):
        d = ezdxf.new()
        d.layers.new("EDGE")
        b = d.blocks.new("UNIT")
        b.add_line((0,0), (5,0))  # Layer 0 inherits EDGE.
        sub = d.blocks.new("SUB")
        sub.add_blockref("UNIT", (2,0), dxfattribs={"layer": "EDGE"})
        ref = d.modelspace().add_blockref("SUB", (10,0), dxfattribs={"rotation":90})
        ref.grid(size=(1,2), spacing=(0,8))
        rule = dict(origin=[0,0], x_axis=[1,0], layers=["edge"], a=[10,10], b=[10,15])
        self.assertEqual(view_edge(d, rule, .00001)[0], "PASS")
        self.assertEqual(view_edge(d, {**rule,"presence":"absent"}, .00001)[0], "FAIL")
        ref.dxf.invisible = 1
        self.assertEqual(view_edge(d, rule, .00001)[0], "FAIL")
        ref.dxf.invisible = 0
        XClip(ref).set_block_clipping_path([(0,0),(1,1)])
        self.assertEqual(view_edge(d, {**rule,"presence":"absent"}, .00001)[0], "NOT_TESTED")

    def test_same_file_layer_case(self):
        d = ezdxf.new(units=4)
        d.layers.new("SECTION")
        for x in (2, 12):
            d.modelspace().add_line((x,0),(x,10),dxfattribs={"layer":"SECTION"})
        d.modelspace().add_text("A", dxfattribs={"layer":"SECTION", "insert": (4,0)})
        rules = [dict(id="width", kind="section_width", layer="section", y=5, x_window=[0,14], expected=10),
                 dict(id="label", kind="text_x", layer="section", text="A", alignment="LEFT", expected=4)]
        spec = dict(format="reference-dxf-spec-1", units="mm",
                    requirements=[dict(r,label=r["id"],locator="test",basis="explicit",tolerance=.01) for r in rules])
        rows = []
        evaluate(d,spec,rows)
        self.assertEqual([r["actual"] for r in rows],[10,4])

    def test_width_at_limit_and_reversed_endpoints(self):
        tol = 1/128
        d = ezdxf.new()
        views = []
        for off in (0, 50):
            pair = [d.modelspace().add_line((off,y),(off+20,y)) for y in (0,10)]
            views.append(dict(name=str(off), handles=[e.dxf.handle for e in pair]))
        rule = {"views":views, "measurement":10}
        for deviation, state in [(tol-.00001,"PASS"), (tol,"PASS"), (tol+.00001,"FAIL")]:
            b = d.entitydb[views[1]["handles"][1]]
            for start, end in [((50,10),(70,10+deviation)), ((70,10+deviation),(50,10))]:
                b.dxf.start, b.dxf.end = start, end
                self.assertEqual(shared_span(d,rule,tol)[0],state)
