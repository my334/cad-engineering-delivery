"""Generate native planar profiles, holes, hatches and dimensions from a typed design order."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

import ezdxf
from ezdxf import zoom
from deliver import require, structured_order, complete_structure
from plate_clearance import check_design
from metrology import SHAPES, precision_audit
from primitives import draw_primitive, grid_pattern
from path_outline import check_path
from curved_profiles import CURVES, draw_curve, pitch_pattern, feature_frame
from engineering_features import RULES
from features import number
from planar_drawing import draw_dimension, simple_profile
from verify_geometry import check


def build_drawing(order, rows):
    requested = [c for row in rows.values() for c in row["checks"]]
    tol = order["geometry_tolerance"]
    check_design(requested, tol)
    profiles = {c["layer"].casefold():c for c in requested if c["kind"] in CURVES
                and isinstance(c.get("layer"), str)}
    doc = ezdxf.new("R2013", setup=True)
    doc.units = order["units"]
    m = doc.modelspace()
    for row in rows.values():
        require(not row.get("open_question"),
                "Unresolved source requirement " + row["id"])
        for c in row["checks"]:
            kind = c["kind"]
            require(kind in SHAPES | {"feature-size", "cut-clearance", "hatch-boundary", "linear-size", "diameter-size"},
                    "Unsupported drafting recipe: " + kind)
            allowed = RULES[kind][1] | {"id", "kind"}
            require(set(c) == allowed, "Missing or extra drawing fields")
            if kind == "cut-clearance":
                continue
            name = c["layer"]
            require(
                isinstance(name, str) and name.strip()
                and name not in doc.layers,
                "Recipe needs a unique dedicated layer")
            doc.layers.new(name)
            if kind in ("line-set", "circular-arc"):
                draw_primitive(m, c, tol)
            elif kind == "path-outline":
                m.add_lwpolyline(check_path(c["vertices"], tol), format="xyb", close=True, dxfattribs={"layer":name})
            elif kind in ("circle-pattern", "bolt-circle", "hole-grid"):
                if kind == "hole-grid":
                    centers, diameter = grid_pattern(c, tol)
                elif kind == "bolt-circle":
                    centers, diameter = pitch_pattern(c, order["geometry_tolerance"])
                else:
                    centers, diameter = c["centers"], number(c["diameter"], "diameter")
                require(diameter > 0, "Invalid diameter")
                for center in centers:
                    require(len(center) == 2, "Expected XY center")
                    m.add_circle(center,
                                 diameter / 2,
                                 dxfattribs={"layer": name})
            elif kind in CURVES:
                draw_curve(m, c, order["geometry_tolerance"])
            elif kind == "polyline-outline":
                vertices = simple_profile(c["vertices"], order["geometry_tolerance"])
                m.add_lwpolyline(vertices, close=True, dxfattribs={"layer": name})
            elif kind == "feature-size":
                draw_dimension(m, c, feature_frame(c, profiles, tol))
            elif kind in ("linear-size", "diameter-size"):
                draw_dimension(m, c)
            else:
                h = m.add_hatch(dxfattribs={"layer": name})
                if c["pattern"].upper() == "SOLID":
                    h.set_solid_fill(color=256)
                else:
                    from ezdxf.tools.pattern import ISO_PATTERN
                    require(c["pattern"].upper() in ISO_PATTERN,
                            "Unknown native pattern")
                    h.set_pattern_fill(c["pattern"].upper(), color=256)
                h.paths.add_polyline_path(c["vertices"], is_closed=True)
    require(requested, "No geometry specified")
    zoom.extents(m)
    return doc


def check_drawing(doc, order, rows, measurements=None, precision=None):
    require(doc.units == order["units"], "Saved DXF has wrong units")
    requested = [c for row in rows.values() for c in row["checks"]]
    report = check(doc, {"checks": requested, "tolerance": order["geometry_tolerance"]})
    if measurements is not None:
        readings = {r["id"]: r for r in report["checks"]}
        for row in rows.values():
            for rule in row["checks"]:
                measurements.append(dict(requirement_id=row["id"], kind=rule["kind"],
                                         **readings[rule["id"]]))
    for result in report["checks"]:
        require(result["status"] == "PASS", str(result))
    result = precision_audit(doc, requested, order["geometry_tolerance"])
    if precision is not None:
        precision.update(result)
    if result["status"] == "FAIL":
        errors = [g for g in result["groups"] if not g["passed"]]
        raise ValueError(f"Nominal geometry outside numerical target: {errors[0]}")
    if order.get("scope") == "complete-modelspace":
        from verify import verify
        structural = complete_structure(order, rows, {"insunits": order["units"],
                                                       "geometry_tolerance": order["geometry_tolerance"]})
        for result in verify(doc, structural)["checks"]:
            require(result["status"] == "PASS", str(result))


def generate(source, output, *, measurements=None, precision=None, order_bytes=None):
    require(output.suffix.lower() == ".dxf", "DXF output requires the .dxf extension")
    order, rows = structured_order(source.read_bytes() if order_bytes is None else order_bytes)
    doc = build_drawing(order, rows)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "candidate.dxf"
        doc.saveas(stage)
        check_drawing(ezdxf.readfile(stage), order, rows, measurements, precision)
        os.link(stage, output)


def main():
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--backend", choices=("ezdxf", "cadplan"), default="ezdxf")
    args = ap.parse_args()
    try:
        if args.backend == "cadplan":
            from order_cadplan import write_plan
            write_plan(args.source, args.output)
        else:
            require(args.output.suffix.lower() != ".dwg", "For native DWG use the CADPlan backend and run_native_dwg.py")
            generate(args.source, args.output)
    except (ValueError, TypeError, KeyError, IndexError, OSError, ImportError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
