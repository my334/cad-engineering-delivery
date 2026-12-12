"""Saved-file regressions, geometry mutations and optional independent readers."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

import ezdxf
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from annotation_review import review_annotations
from calibration import calibrate, project, unproject
from capabilities import confirm_geometry, probe
from deliver import structured_order
from draft import build
from draw_from_order import check_drawing, generate
from measurements import evaluate
from metrology import compare_edges, precision_audit
from opening_review import read_register, review
from path_outline import check_path
from prepare_order import prepare
from run import decode_json
from verify_geometry import check

PUBLIC = ROOT/"assets/public-drawings"
MOUNT = ROOT/"assets/rounded-mount/order.json"


def rules(order):
    return [c for r in order["requirements"] for c in r["checks"]]


class Precision(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def draw(self, source):
        path = self.dir/source.stem
        path = path.with_suffix(".dxf")
        generate(source,path)
        return ezdxf.readfile(path)

    def test_all_public_drawings(self):
        for name,count in (("uno",16),("camera",9),("motor",10),("bracket",29)):
            with self.subTest(name=name):
                source = PUBLIC/(name+".json")
                doc = self.draw(source)
                outcome = precision_audit(doc,rules(decode_json(source.read_bytes())),.001)
                self.assertEqual(sum(g["matched"] for g in outcome["groups"]),count)
                self.assertEqual(outcome["status"],"PASS")
                self.assertLess(outcome["max_matched_error"],1e-10)

    def test_public_cadplan_compilation(self):
        from order_cadplan import compile_order
        plan = compile_order((PUBLIC/"bracket.json").read_bytes())
        self.assertTrue(plan["variables"]["pending_review"])
        arcs = [s["args"] for s in plan["steps"] if s["op"]=="draw_arc"]
        self.assertEqual((arcs[0]["start_angle"],arcs[0]["end_angle"]),(270,90))
        self.assertEqual(sum(s["op"]=="draw_line" for s in plan["steps"]),4)

    def test_public_source_identity(self):
        source = PUBLIC/"uno.json"
        with self.assertRaisesRegex(ValueError,"hash mismatch"):
            build(source,self.dir/"bad",{},reference_document=MOUNT)
        self.assertFalse((self.dir/"bad").exists())
        with self.assertRaisesRegex(ValueError,"document"):
            prepare(source, MOUNT)

    def test_mirrored_bulge_and_self_crossing(self):
        source = PUBLIC/"uno.json"
        doc = self.draw(source)
        poly = doc.modelspace().query("LWPOLYLINE").first
        i = next(i for i,p in enumerate(poly) if p[4] != 0)
        x,y,s,e,b = poly[i]
        poly[i] = x,y,s,e,-b
        self.assertGreater(poly[i][4],0)
        self.assertEqual(check(doc,dict(checks=rules(decode_json(source.read_bytes())),tolerance=.001))["status"],"FAIL")
        with self.assertRaises(ValueError):
            check_path([[0,0,0],[3,3,0],[3,0,0],[0,3,0]], .001)

    def test_arc_and_line_mutations(self):
        source = PUBLIC/"bracket.json"
        d = self.draw(source)
        job = dict(checks=rules(decode_json(source.read_bytes())),tolerance=.001)
        arc = d.modelspace().query("ARC").first
        arc.dxf.start_angle,arc.dxf.end_angle = arc.dxf.end_angle,arc.dxf.start_angle
        d.modelspace().query("LINE").first.dxf.linetype = "CENTER"
        failed = {x["id"] for x in check(d,job)["checks"] if x["status"]=="FAIL"}
        self.assertEqual(failed,{"C-CAP","C-FACE"})

    def test_rotated_grid_pitch(self):
        from primitives import grid_pattern
        rule = dict(kind="hole-grid",layer="BORE",id="C",origin=[4,-2],columns=2,rows=3,
                    pitch_x=10,pitch_y=8,diameter=2,angle_deg=-90)
        expected = [(4,-2),(4,-12),(12,-2),(12,-12),(20,-2),(20,-12)]
        self.assertEqual(list(map(tuple,grid_pattern(rule,.001)[0])),expected)
        d = ezdxf.new()
        d.layers.new("BORE")
        for p in expected:
            d.modelspace().add_circle(p,1,dxfattribs={"layer":"BORE"})
        job = dict(checks=[rule],tolerance=.001)
        self.assertEqual(check(d,job)["checks"][0]["status"],"PASS")
        d.modelspace()[0].translate(0,.0008,0)
        d.modelspace()[1].translate(0,-.0008,0)
        self.assertEqual(check(d,job)["checks"][0]["status"],"FAIL")
        with self.assertRaises(ValueError):
            grid_pattern(dict(rule,columns=True),.001)

    def test_arc_length_and_chord(self):
        source = MOUNT
        d = self.draw(source)
        rule = rules(decode_json(source.read_bytes()))[1]
        c = d.modelspace().query("CIRCLE")
        c[0].translate(.00055,-.00055,0)
        c[1].translate(-.00055,-.00055,0)
        result = check(d,dict(checks=[rule],tolerance=.001))["checks"][0]
        self.assertEqual(result["status"],"FAIL")
        self.assertTrue(all(h["passed"] for h in result["detail"]["holes"]))

    def test_preflight_and_readback_for_concave_clearance(self):
        from plate_clearance import check_design
        boundary = dict(id="out",kind="polyline-outline",layer="OUT",
                        vertices=[[0,0],[30,0],[30,30],[19,30],[19,12],[11,12],[11,30],[0,30]])
        slot = dict(id="slot",kind="straight-slot",layer="CUT",length=22,width=2,center=[15,6],angle_deg=0)
        gap = dict(id="web",kind="cut-clearance",boundary_layer="OUT",cut_layers=["CUT"],minimum=3)
        checks = [boundary,slot,gap]
        order = dict(format="cad-order-1",geometry_tolerance=.001,units=4,scope="complete-modelspace",
                     requirements=[dict(id="a",locator="test",statement="spec",checks=checks)])
        path = self.dir/"u.json"
        path.write_text(json.dumps(order))
        d = self.draw(path)
        d.modelspace()[1].translate(0,14,0)
        slot["center"][1]=20
        with self.assertRaisesRegex(ValueError,"web"):
            check_design(checks,.001)
        result = check(d,dict(checks=checks,tolerance=.001))["checks"][-1]
        self.assertEqual(result["status"],"FAIL")
        self.assertLess(result["detail"]["measured_minimum"],0)

    def test_matcher_reassigns_but_cannot_reuse(self):
        def circle(x):
            return dict(kind="circle",center=[x,0],radius=1)
        expected = [circle(1),circle(0)]
        self.assertTrue(compare_edges(expected,[circle(.5),circle(2)],1)["passed"])
        self.assertFalse(compare_edges(expected,[circle(.5)],1)["passed"])

    def test_strict_target_does_not_change_project(self):
        d = self.draw(MOUNT)
        order,rows = structured_order(MOUNT.read_bytes())
        d.modelspace().query("CIRCLE").first.translate(.00001,0,0)
        self.assertEqual(check(d,dict(checks=rules(order),tolerance=.001))["status"],"PARTIAL_PASS")
        with self.assertRaisesRegex(ValueError,"numerical target"):
            check_drawing(d,order,rows)

    def test_underflow_and_unrepresentable_origin(self):
        with self.assertRaises(ValueError):
            decode_json(b'{"x":1e-400}')
        self.assertEqual(decode_json(b'{"x":0e-400}'),{"x":0})
        rule = dict(id="a",kind="circle-pattern",centers=[[1e12,1e12]],diameter=1,layer="H")
        with self.assertRaisesRegex(ValueError,"local datum"):
            precision_audit(ezdxf.new(),[rule],.001)

    def test_hidden_and_indirect_opening(self):
        d = ezdxf.new()
        d.layers.new("W")
        a = d.modelspace().add_line((0,0),(2,0),dxfattribs={"layer":"W"})
        d.modelspace().add_line((5,0),(9,0),dxfattribs={"layer":"W"})
        job = dict(checks=[dict(id="c",kind="opening",layer="W",a=[2,0],b=[5,0])],tolerance=.001)
        self.assertEqual(check(d,job)["checks"][0]["status"],"PASS")
        a.dxf.invisible=1
        self.assertEqual(check(d,job)["checks"][0]["status"],"FAIL")
        a.dxf.invisible=0
        d.blocks.new("B").add_line((2,0),(5,0),dxfattribs={"layer":"W"})
        d.modelspace().add_blockref("B",(0,0))
        self.assertEqual(check(d,job)["checks"][0]["status"],"NOT_TESTED")

    def test_euclidean_endpoint_and_actual_join(self):
        from geometry import segment_check, circle_tangent_to_segment
        doc = ezdxf.new()
        m = doc.modelspace()
        e = m.add_line((.0008,.0008),(10,0))
        self.assertFalse(segment_check([e],(0,0),(10,0),.001,"single")["pass"])
        arc = m.add_arc((0,0),5,0,90)
        line = m.add_line((5,.0015),(5,10))
        self.assertFalse(circle_tangent_to_segment(arc,line,(5,.00075),.001,.1)["pass"])

    def test_hidden_tangent(self):
        doc = ezdxf.new()
        line = doc.modelspace().add_line((5,0),(5,10))
        arc = doc.modelspace().add_arc((0,0),5,0,90)
        rule = dict(kind="tangent",id="t",arc_handle=arc.dxf.handle,line_handle=line.dxf.handle,
                    endpoint=[5,0],angular_tolerance_deg=.001)
        for e in (arc,line):
            e.dxf.invisible=1
            self.assertEqual(check(doc,dict(checks=[rule],tolerance=.001))["status"],"FAIL")
            e.dxf.invisible=0

    def test_registered_openings_and_held_out_control(self):
        path = ROOT/"assets/opening-review"
        base = decode_json((path/"register.json").read_bytes())
        del base["origin"], base["units_per_pixel"]
        def model(x,y):
            return [4+y/2,10+x/2]
        controls = [dict(pixel=[x,y],model=model(x,y)) for x,y in [(0,0),(60,0),(0,60),(80,80)]]
        base.update(format="opening-register-2",controls=controls,limit_px=.1)
        p = self.dir/"register.json"
        p.write_text(json.dumps(base))
        data = read_register(p,hashlib.sha256(p.read_bytes()).hexdigest(),path/"plan.png")
        d = ezdxf.new(units=4)
        for name in data["layers"].values():
            d.layers.new(name)
        for item in base["openings"]:
            pos = model(*item["pixel"])
            self.assertEqual(unproject(data["calibration"],pos),item["pixel"])
            self.assertEqual(project(data["calibration"],item["pixel"]),pos)
            d.modelspace().add_circle(pos,.1,dxfattribs={"layer":base["layers"][item["kind"]]})
        self.assertEqual(review(d,data)["status"],"PASSED")
        controls[0]["model"][0]+=1
        with self.assertRaisesRegex(ValueError,"residual"):
            calibrate(controls,.1)
        with self.assertRaises(ValueError):
            calibrate([dict(pixel=[p,0],model=[p,0]) for p in (0,1,2)],.1)

    def test_review_collision(self):
        doc = ezdxf.new()
        m = doc.modelspace()
        for x in (0,.5):
            m.add_text("10",dxfattribs={"height":2,"rotation":30}).set_placement((x,0))
        self.assertEqual(review_annotations(doc)["status"],"REVIEW_REQUIRED")

    def test_cross_unit_reference_and_absent_edge(self):
        doc = ezdxf.new(units=1)
        line = doc.modelspace().add_line((0,0),(4,0))
        spec = dict(format="reference-dxf-spec-1",units="in",requirements=[
            dict(id="x",label="void",locator="e",basis="explicit",kind="absent_edge",
                 a=[4,0],b=[6,0],layer="0",tolerance=.0001)])
        evaluate(doc,spec,[])
        line.dxf.end=(5,0)
        with self.assertRaises(ValueError):
            evaluate(doc,spec,[])

    def test_pdf_size_snapshot_and_framing(self):
        folder = build(MOUNT,self.dir/"printed",{},pdf=("A4","1:1"),caption=("Plate","Scope"))
        evidence = decode_json((folder/"report.json").read_bytes())
        self.assertEqual((folder/"order.json").read_bytes(),MOUNT.read_bytes())
        self.assertEqual(evidence["pdf"]["status"],"PASS")
        with pymupdf.open(folder/"drawing.pdf") as pdf:
            self.assertIn("Plate",pdf[0].get_text())
            self.assertAlmostEqual(pdf[0].rect.width*25.4/72,297,places=3)
        with self.assertRaisesRegex(ValueError,"must fit"):
            build(MOUNT,self.dir/"oversize",{},pdf=("A4","10:1"))
        self.assertFalse((self.dir/"oversize").exists())

    def test_pending_cannot_be_published_in_strict_mode(self):
        with self.assertRaisesRegex(ValueError,"Review required"):
            build(PUBLIC/"bracket.json",self.dir/"strict",{},strict_review=True)
        self.assertFalse((self.dir/"strict").exists())

    @unittest.skipUnless(probe()["commands"]["FreeCADCmd"],"Optional FreeCAD")
    def test_freecad_comparison(self):
        for name in ("bracket","uno","camera","motor"):
            source = PUBLIC/(name+".json")
            self.draw(source)
            result = confirm_geometry(self.dir/(name+".dxf"),decode_json(source.read_bytes()))
            self.assertTrue(result["passed"],result)
        doc = ezdxf.readfile(self.dir/"uno.dxf")
        doc.modelspace().query("CIRCLE").first.translate(.2,0,0)
        doc.saveas(self.dir/"shifted.dxf")
        self.assertFalse(confirm_geometry(self.dir/"shifted.dxf",decode_json((PUBLIC/"uno.json").read_bytes()))["passed"])

    @unittest.skipUnless(importlib.util.find_spec("cadquery"),"Optional CadQuery")
    def test_step_both_faces_and_thickness(self):
        from solid import verify_step,plate_design
        folder = build(MOUNT,self.dir/"solid",{},step_thickness=5)
        order = decode_json(MOUNT.read_bytes())
        evidence = verify_step(folder/"model.step",order,5)
        self.assertEqual(evidence["status"],"PASS")
        self.assertEqual(evidence["faces"]["top"]["matched"],16)
        self.assertEqual(verify_step(folder/"model.step",order,6)["status"],"FAIL")
        with self.assertRaises(ValueError):
            plate_design(decode_json((PUBLIC/"camera.json").read_bytes()))
