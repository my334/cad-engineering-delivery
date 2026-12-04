"""Exercise CADPlan compilation and independent acceptance without an AutoCAD session."""
from argparse import Namespace
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ezdxf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from deliver import digest
from order_cadplan import compile_order, validate_plan
from run_native_dwg import independent_acceptance, run

try:
    from src.cad_understanding import plan as dsl
except ImportError:
    dsl = None


def sample(name):
    return ROOT / "assets" / name / "order.json"


def compile_data(order):
    return compile_order(json.dumps(order).encode())


def example_args(plan):
    source = sample("engineering-example")
    return Namespace(source=source, plan=plan, baseline=source.with_name("baseline.json"),
                     baseline_sha256=source.with_name("pin.txt").read_text().strip(),
                     bindings=source.with_name("bindings.json"), document=source.with_name("design.txt"),
                     template=None, timeout=20)


class OrderCompiler(unittest.TestCase):
    def test_all_shipped_orders_have_complete_traceability(self):
        for name in ("engineering-example", "notched-profile", "rounded-mount"):
            with self.subTest(name=name):
                raw = sample(name).read_bytes()
                plan = compile_order(raw)
                self.assertEqual(plan, compile_order(raw))
                self.assertTrue(plan["requires_confirmation"])
                self.assertEqual(plan["variables"]["source_sha256"], digest(raw))
                rows = json.loads(raw)["requirements"]
                expected = [(r["id"], r["locator"], c) for r in rows for c in r["checks"]]
                self.assertEqual(expected, [(r["requirement_id"], r["locator"], r["check"])
                                            for r in plan["constraints"]])
                self.assertEqual([i for c in plan["constraints"] for i in c["step_ids"]],
                                 [s["step_id"] for s in plan["steps"]])
                for c in plan["constraints"]:
                    self.assertEqual(bool(c["step_ids"]), c["check"]["kind"] != "cut-clearance")

    def test_order_units_preserve_coordinates_and_diameters(self):
        order = json.loads(sample("engineering-example").read_bytes())
        for code, label in ((0, "Unitless"), (1, "in"), (4, "mm"), (5, "cm"), (21, "USSurveyFeet")):
            order["units"] = code
            plan = compile_data(order)
            self.assertEqual((plan["variables"]["insunits"], plan["units"]), (code, label))
            holes = [s["args"] for s in plan["steps"] if s["op"] == "draw_circle"]
            self.assertEqual([(h["center_x"], h["center_y"], h["radius"]) for h in holes],
                             [(7, 11, 3.2), (32, 18, 3.2), (53, 9, 3.2)])

    def test_order_specific_clearance_and_unresolved_input(self):
        order = json.loads(sample("rounded-mount").read_bytes())
        web = next(r for r in order["requirements"] if r["checks"][0]["kind"] == "cut-clearance")
        web["checks"][0]["minimum"] = 1.25
        rule = next(c for c in compile_data(order)["constraints"] if c["check"]["kind"] == "cut-clearance")
        self.assertEqual((rule["check"]["minimum"], rule["step_ids"]), (1.25, []))
        web["checks"][0]["minimum"] = 100
        with self.assertRaisesRegex(ValueError, "C-WEB"):
            compile_data(order)
        order["requirements"].remove(web)
        self.assertFalse(any(c["check"]["kind"] == "cut-clearance" for c in compile_data(order)["constraints"]))
        order["requirements"][0]["open_question"] = "Confirm datum"
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            compile_data(order)
        del order["requirements"][0]["open_question"]
        order["requirements"][0]["checks"][0]["kind"] = "unmapped-feature"
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            compile_data(order)

    def test_curves_and_rotated_dimensions_retain_native_semantics(self):
        rounded = compile_order(sample("rounded-mount").read_bytes())
        bulges = [s["args"] for s in rounded["steps"] if s["op"] == "polyline_set_bulge"]
        self.assertEqual([b["index"] for b in bulges], [1, 3, 5, 7, 1, 3])
        for b in bulges[:4]:
            self.assertAlmostEqual(b["bulge"], 2**0.5 - 1)
        self.assertEqual([b["bulge"] for b in bulges[-2:]], [1.0, 1.0])
        plan = compile_order(sample("notched-profile").read_bytes())
        last_y = next(c for c in plan["constraints"] if c["check"]["id"] == "C-Y2")
        dim = next(s for s in plan["steps"] if s["step_id"] == last_y["step_ids"][-1])
        self.assertEqual(dim["op"], "add_rotated_dimension")
        a = dim["args"]
        self.assertCountEqual([(a["x1"], a["y1"]), (a["x2"], a["y2"])], [(80, 0), (55, 18)])
        self.assertAlmostEqual(a["rotation"], 90)
        self.assertAlmostEqual(a["text_x"], 89)


@unittest.skipUnless(dsl, "Optional companion best-cad-mcp required")
class CompanionIntegration(unittest.TestCase):
    def test_real_validator_and_dry_run(self):
        for name in ("engineering-example", "notched-profile", "rounded-mount"):
            validate_plan(compile_order(sample(name).read_bytes()))
        order = json.loads(sample("engineering-example").read_bytes())
        order["requirements"][0]["checks"][0]["layer"] = "$insunits"
        result = dsl.dry_run_cad_plan(compile_data(order))
        self.assertEqual(result["data"]["steps"][1]["args"]["layer"], "$insunits")

    def test_plan_or_baseline_mismatch_stops_before_autocad(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            args = example_args(directory / "plan.json")
            plan = compile_order(args.source.read_bytes())
            altered = copy.deepcopy(plan)
            altered["steps"][1]["args"]["radius"] += 1
            with patch("run_native_dwg.host_roundtrip") as host:
                args.plan.write_text(json.dumps(altered))
                with self.assertRaisesRegex(ValueError, "Reviewed plan differs"):
                    run(args, directory, {})
                args.plan.write_text(json.dumps(plan))
                args.baseline_sha256 = "0" * 64
                with self.assertRaisesRegex(ValueError, "digest differs"):
                    run(args, directory, {})
                host.assert_not_called()

    def test_default_cli_and_plan_output_are_distinct_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            args = [sys.executable, str(ROOT / "scripts/draw_from_order.py"),
                    "--source", str(sample("engineering-example"))]
            plan = directory / "drawing.json"
            cadplan = [*args, "--backend", "cadplan", "--output", str(plan)]
            subprocess.run(cadplan, check=True, capture_output=True)
            saved = plan.read_bytes()
            self.assertNotEqual(subprocess.run(cadplan, capture_output=True).returncode, 0)
            self.assertEqual(plan.read_bytes(), saved)
            dxf = directory / "default.dxf"
            subprocess.run([*args, "--output", str(dxf)], check=True, capture_output=True)
            self.assertEqual(len(ezdxf.readfile(dxf).modelspace()), 4)
            fake_dwg = directory / "fake.dwg"
            self.assertNotEqual(subprocess.run([*args, "--output", str(fake_dwg)],
                                               capture_output=True).returncode, 0)
            self.assertFalse(fake_dwg.exists())

    @unittest.skipIf(sys.platform == "win32", "Negative test requires a host without Windows")
    def test_missing_host_reports_not_tested_and_preserves_first_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            args = example_args(directory / "order.cadplan.json")
            args.plan.write_text(json.dumps(compile_order(args.source.read_bytes())))
            out = directory / "run"
            command = [sys.executable, str(ROOT / "scripts/run_native_dwg.py"), "--execute",
                       "--source", str(args.source), "--plan", str(args.plan), "--run-dir", str(out),
                       "--baseline", str(args.baseline), "--baseline-sha256", args.baseline_sha256,
                       "--document", str(args.document), "--bindings", str(args.bindings)]
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)
            saved = (out / "host-report.json").read_bytes()
            result = json.loads(saved)
            self.assertEqual(result["plan_validation"], "VALIDATED_AND_DRY_RUN")
            self.assertEqual((result["native_readback"], result["order_acceptance"]),
                             ("NOT_TESTED", "NOT_TESTED"))
            self.assertFalse((out / "candidate.dwg").exists())
            self.assertFalse((out / "acceptance.json").exists())
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)
            self.assertEqual((out / "host-report.json").read_bytes(), saved)

    def test_replay_fixture_plan_and_reject_changed_geometry(self):
        # Execute the real DSL and substitute only its CAD tool dispatch. This
        # fixture writes DXF for the independent verifier and never calls AutoCAD.
        plan = compile_order(sample("engineering-example").read_bytes())
        for change, status in ((0, "BASELINE_CHECKS_PASSED"), (1, "FAILED")):
            with self.subTest(radius_error=change), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                doc = ezdxf.new("R2013")
                doc.units = plan["variables"]["insunits"]
                model = doc.modelspace()

                def circle(center_x, center_y, radius, layer):
                    return model.add_circle((center_x, center_y), radius + change, dxfattribs={"layer": layer})

                def polyline(points, closed, layer):
                    return model.add_lwpolyline(list(zip(points[::2], points[1::2])), close=closed,
                                                dxfattribs={"layer": layer})

                def hatch(pattern_name, associativity, layer):
                    self.assertFalse(associativity)
                    entity = model.add_hatch(dxfattribs={"layer": layer})
                    entity.set_pattern_fill(pattern_name)
                    return entity

                def loop(handle, boundary_handles):
                    border, = boundary_handles
                    doc.entitydb[handle].paths.add_polyline_path(doc.entitydb[border].get_points("xy"),
                                                                is_closed=True)

                def capture(fn):
                    def create(**args):
                        return {"handle": fn(**args).dxf.handle}
                    return create

                dispatch = dict(create_layer=lambda name: doc.layers.new(name).dxf.name,
                                draw_circle=capture(circle), draw_polyline=capture(polyline),
                                add_hatch=capture(hatch), hatch_add_boundary=loop,
                                delete_entity=lambda handle: model.delete_entity(doc.entitydb[handle]))
                with patch.object(dsl, "_tool_dispatch", return_value=dispatch):
                    result = dsl.execute_cad_plan(plan, allow_modify=True, transactional=False,
                                                  validate_after_plan=False)
                self.assertTrue(result["ok"], result["message"])
                self.assertCountEqual([e.dxftype() for e in model], ["CIRCLE"] * 3 + ["HATCH"])
                dxf = directory / "reopened.dxf"
                doc.saveas(dxf)
                # The runner binds its independent report to both files. These bytes
                # are solely a hash fixture; host_roundtrip is never invoked here.
                (directory / "candidate.dwg").write_bytes(b"offline hash fixture")
                args = example_args(None)
                report = dict(readback_sha256=digest(dxf.read_bytes()),
                              source_sha256=digest(args.source.read_bytes()),
                              bindings_sha256=digest(args.bindings.read_bytes()),
                              dwg_sha256=digest(b"offline hash fixture"))
                self.assertEqual(independent_acceptance(args, directory, report), int(bool(change)))
                self.assertEqual(report["order_acceptance"], status)
                result = json.loads((directory / "acceptance.json").read_bytes())
                self.assertFalse(result["engineering_release"])
                if change:
                    hole = next(r for r in result["requirements"] if r["id"] == "H01")
                    self.assertEqual(hole["verification"]["status"], "FAIL")
