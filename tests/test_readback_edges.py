"""Boundaries where an apparently valid drawing, order or dimension can mislead."""
import copy
import json
from pathlib import Path
import random
import sys
import unittest

import ezdxf
from ezdxf.math import Vec2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from deliver import source_rows
from engineering_features import hatch_polygon, hole_group
from features import dimension
from run import decode_json


class ReadbackEdges(unittest.TestCase):
    def setUp(self):
        self.doc = ezdxf.new("R2013")
        self.doc.layers.new("Holes")
        self.model = self.doc.modelspace()

    def circle(self, xy, diameter=2):
        return self.model.add_circle(xy, diameter / 2, dxfattribs={"layer": "Holes"})

    def holes(self, centers, tol):
        return hole_group(self.doc, {"centers": centers, "diameter": 2, "layer": "HOLES"}, tol)

    def test_block_bore_only_counts_placed_definitions(self):
        self.circle((0, 0))
        b = self.doc.blocks.new('Extra')
        b.add_circle((1, 0), 1, dxfattribs={'layer': 'Holes'})
        self.assertEqual(self.holes([(0, 0)], 1e-5)[0], 'PASS')
        self.model.add_blockref(b.name, (5, 6))
        status, detail = self.holes([(0, 0)], 1e-5)
        self.assertEqual((status, detail["unexpected"][0]["center"]), ("FAIL", [6,6]))
        self.assertEqual(len(detail["unexpected"][0]["insert_path"]), 1)
        self.assertEqual(self.holes([(2, 0)], 1e-5)[0], 'FAIL')

    def test_nested_block_on_other_layer_or_inheriting_target_layer(self):
        self.circle((0, 0))
        child = self.doc.blocks.new('Child')
        child.add_circle((0, 0), 1)
        parent = self.doc.blocks.new('Parent')
        parent.add_blockref(child.name, (0, 0))
        self.model.add_blockref(parent.name, (2, 0))
        self.assertEqual(self.holes([(0, 0)], 1e-5)[0], 'PASS')
        parent.add_blockref(child.name, (1, 0), dxfattribs={'layer': 'Holes'})
        self.assertEqual(self.holes([(0, 0)], 1e-5)[1]["unexpected"][0]["center"], [3,0])

    def test_block_hatch_propagates_to_order_review(self):
        from service_job import assess
        vertices = [(0, 0), (3, 0), (0, 4)]
        self.model.add_hatch(dxfattribs={'layer': 'Holes'}).paths.add_polyline_path(vertices)
        b = self.doc.blocks.new('ExtraFill')
        b.add_hatch(dxfattribs={'layer': 'Holes'}).paths.add_polyline_path(vertices)
        self.model.add_blockref(b.name, (10, 5))
        job = {'requirements': [{'id': 'R', 'source': 'table', 'checks': ['C']}],
               'checks': [{'id': 'C', 'kind': 'hatch-boundary', 'layer': 'HOLES',
                           'vertices': vertices, 'pattern': 'SOLID'}], 'tolerance': 1e-5}
        result = assess(self.doc, job)
        self.assertEqual(result['local_checks'][0]['detail']['unmeasured_blocks'], ['ExtraFill'])
        self.assertEqual(result['requirements'][0]['status'], 'REVIEW_REQUIRED')

    def test_unresolved_external_reference_does_not_clear_hole_check(self):
        self.circle((0, 0))
        self.doc.add_xref_def(filename='source.dxf', name='External')
        self.model.add_blockref('External', (20, 0))
        self.assertEqual(self.holes([(0, 0)], 1e-5)[1]['unmeasured_blocks'], ['External'])

    def test_hole_matches_against_exhaustive_distance(self):
        rng = random.Random(814)
        centers = [(x + .5, y - .5) for x in range(-9, 10, 3) for y in range(-9, 10, 3)]
        positions = [(x + rng.choice([-1, -.5, 0, .5, 1]), y) for x, y in centers]
        positions += [positions[0], (-100, 33)]
        rng.shuffle(positions)
        actual = [(Vec2(p), self.circle(p).dxf.handle) for p in positions]
        status, report = self.holes(centers, 1)
        self.assertEqual(status, "FAIL")
        for p, reading in zip(centers, report["holes"]):
            wanted = [h for xy, h in actual if xy.distance(p) <= 1]
            self.assertEqual([e["handle"] for e in reading["matches"]], wanted)
            self.assertEqual(reading["passed"], len(wanted) == 1)
        extra = [h for xy, h in actual if all(xy.distance(p) > 1 for p in centers)]
        self.assertEqual([e["handle"] for e in report["unexpected"]], extra)

    def test_touching_tolerance_regions_are_ambiguous(self):
        for centers in [[(-1, 0), (1, 0)], [(1, 1), (1, 1)]]:
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                self.holes(centers, 1)

    def test_very_small_tolerance_far_from_origin(self):
        self.circle((1e12, -1e12))
        self.assertEqual(self.holes([(1e12, -1e12)], 5e-324)[0], "PASS")

    def test_strict_hull_rejects_star_repeat_and_interior(self):
        ring = [(0, 2), (2, 1), (1, -2), (-1, -2), (-2, 1)]
        for bad in [ring[::2] + ring[1::2], ring + [ring[0]], ring[:2] + [(0, 0)] + ring[2:]]:
            with self.assertRaises(ValueError):
                hatch_polygon(self.doc, {"vertices": bad, "layer": "FILL", "pattern": "SOLID"}, 1e-6)

    def test_native_hatch_only_order(self):
        from verify import verify
        from engineering_features import hatch_polygon
        vertices = [(0, 0), (10, 0), (10, 4), (0, 4)]
        self.model.add_hatch(dxfattribs={"layer": "Holes"}).paths.add_polyline_path(vertices, is_closed=True)
        result, _ = hatch_polygon(self.doc, {"vertices": vertices, "layer": "Holes", "pattern": "SOLID"}, 1e-6)
        self.assertEqual(result, "PASS")
        checks = verify(self.doc, {"insunits": self.doc.units, "geometry_tolerance": 1e-6})
        self.assertTrue(all(c["status"] == "PASS" for c in checks["checks"]))

    def test_hidden_linear_dimension(self):
        d = self.model.add_linear_dim(base=(0, 3), p1=(0, 0), p2=(10, 0))
        d.render()
        d.dimension.dxf.invisible = 1
        result, _ = dimension(self.doc, {"handle": d.dimension.dxf.handle,
                                         "measurement": 10, "anchors": [[0, 0], [10, 0]]}, 1e-5)
        self.assertEqual(result, "FAIL")

    def test_nonfinite_and_duplicate_json(self):
        for invalid in [b'{"n":1e999}', b'{"n":-1e999}', b'{"n":NaN}', b'{"n":1,"n":2}']:
            with self.assertRaises(ValueError):
                decode_json(invalid)

    def test_utf8_bom_and_boolean_source_values(self):
        example = ROOT / "assets/engineering-example"
        source = (example / "order.json").read_bytes()
        base = json.loads((example / "baseline.json").read_bytes())
        self.assertEqual(source_rows(b"\xef\xbb\xbf" + source, base), source_rows(source, base))
        order = json.loads(source)
        order["requirements"][0]["checks"][0]["centers"][0][0] = True
        modified = copy.deepcopy(base)
        modified["job"]["checks"][0]["centers"][0][0] = 1
        with self.assertRaisesRegex(ValueError, "differs from source"):
            source_rows(json.dumps(order).encode(), modified)
