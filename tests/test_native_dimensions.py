"""Round-trip drawing and validation regressions for non-linear native dimensions."""
from pathlib import Path
import sys
import tempfile
import unittest

import ezdxf
from ezdxf.math import Vec3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_dimensions import add_directed_angle, add_radial_dimension
from verify_geometry import check


class NativeDimensions(unittest.TestCase):

    def setUp(self):
        self.doc = ezdxf.new("R2013", setup=True)
        self.layout = self.doc.modelspace()
        self.tol = .00001
        self.arc = self.layout.add_arc((21, 33), 11.5, 315, 50)
        self.radius = add_radial_dimension(self.layout,
                                           self.arc, (32.5, 33),
                                           tolerance=self.tol,
                                           override={
                                               "dimlfac": .1,
                                               "dimdec": 2,
                                               "dimdsep": 46
                                           })
        self.angle = add_directed_angle(self.layout, (0, 9), (0, 0), (4, 0),
                                        (0, 4),
                                        override={
                                            "dimadec": 2,
                                            "dimaunit": 0
                                        })
        self.radius_rule = dict(id="radius",
                                kind="radius-dimension",
                                handle=self.radius.dxf.handle,
                                feature_handle=self.arc.dxf.handle,
                                center=[21, 33],
                                radius=11.5,
                                display={"scale": .1})
        self.angle_rule = dict(id="angle",
                               kind="angular-dimension",
                               handle=self.angle.dxf.handle,
                               vertex=[0, 0],
                               ray_points=[[4, 0], [0, 4]],
                               degrees=90,
                               tolerance_deg=.001)

    def saved_check(self, rule):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "drawing.dxf"
            self.doc.saveas(path)
            return check(ezdxf.readfile(path), {
                "tolerance": self.tol,
                "checks": [rule]
            })["checks"][0]

    def test_saved_radius_mixed_units_and_wraparound_arc(self):
        reading = self.saved_check(self.radius_rule)
        self.assertEqual(reading["status"], "PASS")
        self.assertAlmostEqual(reading["detail"]["displayed"], 1.15)

    def test_defining_point_on_the_parent_circle_but_outside_the_arc(self):
        self.radius.dxf.defpoint4 = (9.5, 33, 0)
        result = self.saved_check(self.radius_rule)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["detail"]["attachment_on_curve"])
        self.assertAlmostEqual(result["detail"]["measurement"], 11.5)

    def test_cached_radial_arrow_can_disagree_with_the_definition_point(self):
        block = self.doc.blocks[self.radius.dxf.geometry]
        arrow = block.query("INSERT").first
        arrow.dxf.insert += Vec3(1, 0)
        result = self.saved_check(self.radius_rule)
        self.assertEqual(result["status"], "FAIL")
        self.assertIn("arrow tip differs", result["detail"]["reason"])

    def test_plain_text_cannot_substitute_the_native_entity(self):
        note = self.layout.add_text("R1.15")
        result = self.saved_check({
            **self.radius_rule, "handle": note.dxf.handle
        })
        self.assertEqual(result["status"], "FAIL")

    def test_saved_angle(self):
        result = self.saved_check(self.angle_rule)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["detail"]["displayed"], 90)

    def test_saved_angle_arc_covers_the_wrong_sector(self):
        block = self.doc.blocks[self.angle.dxf.geometry]
        arc = block.query("ARC").first
        arc.dxf.start_angle, arc.dxf.end_angle = 90, 360
        result = self.saved_check(self.angle_rule)
        self.assertEqual(result["status"], "FAIL")
        self.assertIn("sector", result["detail"]["reason"])

    def test_second_saved_arc_outside_sector(self):
        block = self.doc.blocks[self.angle.dxf.geometry]
        arc = block.query("ARC").first
        block.add_arc(arc.dxf.center, arc.dxf.radius, 180, 190)
        self.assertEqual(self.saved_check(self.angle_rule)["status"], "FAIL")

    def test_correct_text_wrong_angular_direction(self):
        a, b = self.angle.dxf.defpoint2, self.angle.dxf.defpoint3
        self.angle.dxf.defpoint2, self.angle.dxf.defpoint3 = b, a
        result = self.saved_check(self.angle_rule)
        self.assertEqual(result["status"], "FAIL")
        self.assertAlmostEqual(result["detail"]["measurement"], 270)


if __name__ == "__main__":
    unittest.main(verbosity=2)
