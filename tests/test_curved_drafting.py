"""Check authored geometry and deliberate changes against independent design dimensions."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

import ezdxf
from ezdxf.math import Vec2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from draw_from_order import generate
from plate_clearance import Cut, gap
from prepare_order import prepare
from run import worker


class CurvedDrafting(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.source = ROOT / "assets/rounded-mount/order.json"
        self.order = json.loads(self.source.read_bytes())
        self.base, _ = prepare(self.source)
        self.path = self.work / "plate.dxf"

    def test_reopen_and_dimensions(self):
        generate(self.source, self.path)
        results = worker(self.path, self.base["structure"], self.base["job"])
        self.assertEqual(results["status"], "PASS_DECLARED_SCOPE")
        doc = ezdxf.readfile(self.path)
        dims = {e.dxf.layer: e for e in doc.modelspace().query("DIMENSION")}
        self.assertAlmostEqual(dims["DIM_DL"].get_measurement(), 36)
        self.assertAlmostEqual(dims["DIM_DS"].get_measurement(), 10)
        self.assertAlmostEqual(dims["DIM_DL"].dxf.angle % 180, 30)
        self.assertAlmostEqual(dims["DIM_DS"].dxf.angle % 180, 120)
        web = next(r for r in results["local_checks"] if r["id"] == "C-WEB")
        self.assertAlmostEqual(web["detail"]["measured_minimum"], 120 - (88 + 13 * 3**.5 / 2 + 5))

    def test_stale_or_inverted_geometry(self):
        generate(self.source, self.path)
        for fault, ids in [("inward cap", {"C-SLOT", "C-WEB"}), ("flatten corner", {"C-OUT"}),
                           ("shift hole phase", {"C-BORES"}), ("cross edge", {"C-SLOT", "C-WEB"}),
                           ("wrong slot dimension", {"C-DL"})]:
            with self.subTest(fault=fault):
                doc = ezdxf.readfile(self.path)
                m = doc.modelspace()
                slot = m.query('LWPOLYLINE[layer=="SLOT"]').first
                if fault in ("inward cap", "flatten corner"):
                    p = slot if fault == "inward cap" else m.query('LWPOLYLINE[layer=="PLATE"]').first
                    x,y,s,e,b = p[1]
                    p[1] = (x,y,s,e,-b if fault == "inward cap" else 0)
                elif fault == "shift hole phase":
                    for c in m.query('CIRCLE'):
                        pos = Vec2(c.dxf.center) - Vec2(37,38)
                        c.dxf.center = Vec2(37,38) + pos.rotate_deg(11)
                elif fault == "cross edge":
                    slot.translate(20,0,0)
                else:
                    dim = m.query('DIMENSION[layer=="DIM_DL"]').first
                    doc.blocks.get(dim.dxf.geometry).query("MTEXT").first.text = "26"
                out = self.work / (fault + ".dxf")
                doc.saveas(out)
                report = worker(out, self.base["structure"], self.base["job"])
                self.assertEqual(report["status"], "FAILED")
                nonpassing = {r["id"] for r in report["local_checks"] if r["status"] != "PASS"}
                self.assertTrue(ids <= nonpassing, nonpassing)

    def test_invalid_design_never_publishes(self):
        for identifier, values in [("SLOT", {"length":9}), ("OUT", {"radius":38}),
                                  ("BORES", {"count":True}), ("BORES", {"hole_diameter":30}),
                                  ("SLOT", {"center":[40,40]}), ("WEB", {"minimum":16}),
                                  ("SLOT", {"center":[7,7],"angle_deg":45}),
                                  ("WEB", {"cut_layers":["SLOT","INVENTED"]})]:
            with self.subTest(identifier=identifier,values=values):
                order = copy.deepcopy(self.order)
                rule = next(r["checks"][0] for r in order["requirements"] if r["id"] == identifier)
                rule.update(values)
                source = self.work/"invalid.json"
                source.write_text(json.dumps(order))
                with self.assertRaises(ValueError):
                    generate(source,self.path)
                self.assertFalse(self.path.exists())

    def test_slot_spines(self):
        def cut(a,b,r):
            return Cut("",Vec2(a),Vec2(b),r)
        a = cut((-10,0),(10,0),2)
        for b, expected in [(cut((0,-10),(0,10),2),-4), (cut((0,6),(8,6),1),3),
                            (cut((13,4),(13,4),1),2), (cut((12,0),(15,0),1),-1)]:
            self.assertAlmostEqual(gap(a,b),expected)
            self.assertAlmostEqual(gap(b,a),expected)

    def test_layout_orders_dimensions_before_features(self):
        self.order["requirements"].reverse()
        source = self.work/"reverse.json"
        source.write_text(json.dumps(self.order))
        generate(source,self.path)
        self.assertEqual(len(ezdxf.readfile(self.path).modelspace()),10)

    def test_controls_for_short_and_reversed_dimensions(self):
        from planar_drawing import draw_dimension, measured_dimension
        for axis, size in (("X",.6), ("Y",1.5), ("X",12), ("Y",20)):
            for sign in (-1,1):
                doc = ezdxf.new("R2013",setup=True)
                doc.layers.new("DIM")
                anchors = [[size,0],[0,0]] if axis=="X" else [[0,size],[0,0]]
                rule = dict(kind="linear-size",layer="DIM",axis=axis,anchors=anchors,
                            measurement=size,line_position=sign*6)
                draw_dimension(doc.modelspace(),rule)
                status,detail = measured_dimension(doc,rule,.001)
                self.assertEqual(status,"PASS",detail)
