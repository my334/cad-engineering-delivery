"""Read native XY-model features; unsupported representations remain reviewable."""
import math
import re
from collections import defaultdict
from ezdxf.tools.pattern import ISO_PATTERN, IMPERIAL_PATTERN, scale_pattern
from ezdxf.math import Vec2, convex_hull_2d, is_convex_polygon_2d
from service_job import CHECK_FIELDS
from primitives import grid_pattern, primitive_measure
from path_outline import path_measure
from features import number, selected, visible
from block_circles import placed_circles
from plate_clearance import measure_clearance
from curved_profiles import CURVES, curve_measure, pitch_pattern
from layer_geometry import isolated_layer, inserted_layers, layer_result, same_loop
from planar_drawing import outline, measured_dimension, xy_point as xy
from native_dimensions import RULES as NATIVE_DIMENSION_RULES


def hole_group(doc, rule, tol, *, by_layer=None, indirect=None, placed=None):
    centers = [xy(c) for c in rule["centers"]]
    diameter = number(rule["diameter"], "diameter")
    if not centers or diameter <= 0:
        raise ValueError("At least one hole and a positive diameter required")

    # A power-of-two cell is at least two tolerances wide. Integer ratios keep
    # the bucket exact even for subnormal tolerances or large drawing origins.
    exponent = math.frexp(tol)[1] + 1
    def cell_coordinate(value):
        numerator, denominator = value.as_integer_ratio()
        if exponent >= 0:
            return numerator // (denominator << exponent)
        return (numerator << -exponent) // denominator

    buckets = defaultdict(list)
    def nearby(center, radius):
        x, y = map(cell_coordinate, center)
        for i in (x - 1, x, x + 1):
            for j in (y - 1, y, y + 1):
                for index in buckets.get((i, j), ()):
                    if center.distance(centers[index]) <= radius:
                        yield index

    for index, center in enumerate(centers):
        if next(nearby(center, 2 * tol), None) is not None:
            raise ValueError("Ambiguous expected centers")
        buckets[tuple(map(cell_coordinate, center))].append(index)
    layer = rule["layer"].casefold()
    model = (by_layer.get(layer, ()) if by_layer is not None else
             [e for e in doc.modelspace() if e.dxf.layer.casefold() == layer])
    if placed is None:
        placed = placed_circles(doc, doc.modelspace().query("INSERT"), {layer}, tol)
    placed_readings, pending = placed
    unknown = pending.get(layer,set()) | pending.get(None,set())
    evidence = []
    for e in model:
        if e.dxftype() == "INSERT":
            continue
        if e.dxftype() != "CIRCLE":
            return "NOT_TESTED", {"layer":layer, "unsupported_entities":[e.dxftype()]}
        if (not e.dxf.extrusion.isclose((0, 0, 1)) or abs(e.dxf.center.z) > tol
                or e.dxf.thickness):
            return "NOT_TESTED", {"handle":e.dxf.handle, "reason":"Non-XY hole"}
        evidence.append(dict(handle=e.dxf.handle, center=list(Vec2(e.dxf.center)),
                             diameter=2 * e.dxf.radius, visible=visible(doc, e)))
    evidence.extend(placed_readings.get(layer,()))
    matches_by_center = [[] for _ in centers]
    extra = []
    for reading in evidence:
        center = Vec2(reading["center"])
        index = next(nearby(center, tol), None)
        if index is None:
            extra.append(reading)
        else:
            matches_by_center[index].append(reading)
    readings = []
    for center, matches in zip(centers, matches_by_center):
        ok = (len(matches) == 1 and abs(matches[0]["diameter"] - diameter) <= tol
              and matches[0]["visible"])
        readings.append(dict(expected_center=list(center), expected_diameter=diameter,
                             matches=matches, passed=ok))
    passed = all(r["passed"] for r in readings) and not extra
    detail = dict(holes=readings, unexpected=extra, count=len(evidence))
    if unknown:
        detail["unmeasured_blocks"] = sorted(unknown)
        certified_error = bool(extra) or any(r["matches"] and not r["passed"] for r in readings)
        return ("FAIL" if certified_error else "NOT_TESTED"), detail
    return ("PASS" if passed else "FAIL"), detail


def bolt_circle(doc, rule, tol, **options):
    centers, diameter = pitch_pattern(rule, tol)
    state, detail = hole_group(doc, {"centers": [list(c) for c in centers], "diameter": diameter,
                                      "layer": rule["layer"]}, tol, **options)
    if state != "PASS":
        return state, detail
    origin = xy(rule["center"])
    pitch = rule["pitch_diameter"]
    diameters = [2 * origin.distance(Vec2(h["matches"][0]["center"])) for h in detail["holes"]]
    points = [Vec2(h["matches"][0]["center"]) for h in detail["holes"]]
    chord = pitch * math.sin(math.pi / len(points))
    lengths = [p.distance(q) for p, q in zip(points, points[1:]+points[:1])]
    detail.update(expected_pitch_diameter=pitch, measured_pitch_diameters=diameters,
                  expected_chord=chord, measured_chords=lengths)
    ok = (all(abs(d-pitch) <= tol + 4*math.ulp(pitch) for d in diameters)
          and all(abs(d-chord) <= tol + 4*math.ulp(chord) for d in lengths))
    return ("PASS" if ok else "FAIL"), detail


def hole_grid(doc, rule, tol, **options):
    centers, diameter = grid_pattern(rule, tol)
    state, detail = hole_group(doc, dict(layer=rule["layer"], diameter=diameter,
                                         centers=[list(c) for c in centers]), tol, **options)
    if state != "PASS":
        return state, detail
    width = rule["columns"]
    points = [Vec2(h["matches"][0]["center"]) for h in detail["holes"]]
    pitches = {"x": [], "y": []}
    for i, p in enumerate(points):
        if i % width:
            pitches["x"].append(p.distance(points[i-1]))
        if i >= width:
            pitches["y"].append(p.distance(points[i-width]))
    detail["measured_pitches"] = pitches
    ok = all(abs(actual-rule["pitch_"+axis]) <= tol + 4*math.ulp(rule["pitch_"+axis])
             for axis, readings in pitches.items() for actual in readings)
    return ("PASS" if ok else "FAIL"), detail


def check_pattern_definition(doc, hatch, name):
    library = ISO_PATTERN if doc.header.get("$MEASUREMENT", 1) else IMPERIAL_PATTERN
    if name not in library or hatch.dxf.pattern_double:
        return "NOT_TESTED", {"reason": "Custom or doubled pattern needs an independent definition"}
    expected = scale_pattern(library[name], hatch.dxf.pattern_scale, hatch.dxf.pattern_angle)
    lines = list(hatch.pattern.lines)
    detail = {"expected_family_angles": [r[0] for r in expected],
              "saved_family_angles": [line.angle for line in lines]}
    if len(lines) != len(expected):
        return "FAIL", detail
    # The order of the line families has no effect on a fill. Allow a common
    # translation of the pattern origin, and arbitrary phase for one solid family.
    def same(actual, row):
        angle, _, offset, dashes = row
        delta = (actual.angle - angle + 180) % 360 - 180
        direction = Vec2.from_deg_angle(angle)
        if not dashes and not actual.dash_length_items:
            return (abs((delta + 90) % 180 - 90) < 1e-7 and
                    math.isclose(abs(direction.det(actual.offset)), abs(direction.det(Vec2(offset))),
                                 rel_tol=1e-7, abs_tol=1e-9))
        return (abs(delta) < 1e-7 and actual.offset.isclose(offset, rel_tol=1e-7, abs_tol=1e-9)
                and len(dashes) == len(actual.dash_length_items)
                and all(math.isclose(x, y, rel_tol=1e-7, abs_tol=1e-9)
                        for x, y in zip(dashes, actual.dash_length_items)))

    shifts = []
    for row in expected:
        match = next((i for i, line in enumerate(lines) if same(line, row)), None)
        if match is None:
            return "FAIL", detail
        line = lines.pop(match)
        shifts.append(line.base_point - Vec2(row[1]))
    if any(not shift.isclose(shifts[0], abs_tol=1e-8, rel_tol=1e-9) for shift in shifts):
        return "NOT_TESTED", {**detail, "reason": "Pattern line origins require phase verification"}
    return "PASS", detail


def hatch_polygon(doc, rule, tol, *, by_layer=None, indirect=None):
    points = [xy(p) for p in rule["vertices"]]
    if not is_convex_polygon_2d(points, strict=True):
        raise ValueError("Expected a simple strictly convex polygon")
    # Exact cyclic order on the hull rejects stars, repeated and interior
    # vertices. Keep the original near-collinearity check above.
    hull = convex_hull_2d(points)[:-1]
    if not same_loop(points, hull, 0):
        raise ValueError("Polygon crosses itself or has duplicate or collinear vertices")
    es, error = isolated_layer(doc, rule["layer"], "HATCH", by_layer)
    if error:
        return error
    if len(es) != 1:
        return "FAIL", {
            "expected_count": 1,
            "actual_count": len(es),
            "layer": rule["layer"]
        }
    h = es[0]
    if not h.dxf.extrusion.isclose(
        (0, 0, 1)) or abs(h.dxf.elevation.z) > tol or len(h.paths) != 1:
        return "NOT_TESTED", {
            "handle": h.dxf.handle,
            "reason": "Requires one XY loop without islands"
        }
    path = h.paths[0]
    if hasattr(path, "vertices"):
        if any(v[2] for v in path.vertices):
            return "NOT_TESTED", {"reason": "Curved hatch boundary"}
        actual = [Vec2(v) for v in path.vertices]
        closed = bool(path.is_closed)
    else:
        if not path.edges or any(e.__class__.__name__ != "LineEdge"
                                 for e in path.edges):
            return "NOT_TESTED", {"reason": "Unsupported edge path"}
        actual = [Vec2(e.start) for e in path.edges]
        closed = all(
            Vec2(e.end).distance(actual[(n + 1) % len(actual)]) <= tol
            for n, e in enumerate(path.edges))
    pattern = rule["pattern"].upper()
    actual_pattern = h.dxf.pattern_name.upper()
    same_pattern = actual_pattern == pattern and bool(
        h.dxf.solid_fill) == (pattern == "SOLID")
    if h.gradient or (not h.dxf.solid_fill and
                      (not h.pattern or not h.pattern.lines)):
        return "NOT_TESTED", {
            "handle": h.dxf.handle,
            "reason": "Gradient or missing pattern definition"
        }
    passed = closed and same_loop(points, actual,
                                  tol) and same_pattern and visible(doc, h)
    detail = dict(
        handle=h.dxf.handle,
        expected_vertices=[list(v) for v in points],
        actual_vertices=[list(v) for v in actual],
        closed=closed,
        expected_pattern=pattern,
        actual_pattern=actual_pattern)
    if passed and pattern != "SOLID":
        state, family_detail = check_pattern_definition(doc, h, pattern)
        detail.update(family_detail)
        if state != "PASS":
            return state, detail
    return layer_result(doc, rule["layer"], passed, detail, indirect)


def angle_evidence(doc, rule, tol):
    """Paired orthographic model-space lines, increasing X; inclination is unsigned in [0,90]."""
    endpairs = []
    for key in ("front_handle", "plan_handle"):
        e = selected(doc, rule[key], "LINE")
        if e is None or not visible(doc, e):
            return "FAIL", {"missing_or_hidden": key, "handle": rule[key]}
        if max(abs(e.dxf.start.z), abs(e.dxf.end.z)) > tol:
            return "NOT_TESTED", {"reason": "Requires XY drawing views"}
        endpairs.append(
            sorted((Vec2(e.dxf.start), Vec2(e.dxf.end)), key=lambda p: p.x))
    (p, q), (a, b) = endpairs
    if rule["front_handle"].upper() == rule["plan_handle"].upper():
        raise ValueError("Two distinct view entities required")
    if min(q.x - p.x, b.x - a.x) <= tol:
        return "NOT_TESTED", {
            "reason": "Requires distinguishable left/right projectors"
        }
    if max(abs(p.x - a.x), abs(q.x - b.x)) > tol:
        return "FAIL", {
            "reason": "Projection endpoints are not on common projectors"
        }
    dx = q.x - p.x
    z = abs(q.y - p.y)
    depth = abs(b.y - a.y)
    values = {
        "front": math.atan2(z, dx),
        "plan": math.atan2(depth, dx),
        "true_hp": math.atan2(z, math.hypot(dx, depth)),
        "true_vp": math.atan2(depth, math.hypot(dx, z))
    }
    mode = rule["mode"]
    actual = math.degrees(values[mode])
    target = number(rule["degrees"], "expected degrees")
    delta = number(rule["tolerance_deg"], "degree tolerance")
    if not (0 <= target <= 90 and 0 < delta < 90):
        raise ValueError("Invalid acute-angle contract")
    ev = {
        "mode": mode,
        "geometry_degrees": actual,
        "expected": target,
        "tolerance_deg": delta
    }
    passed = abs(actual - target) <= delta
    if not any(k in rule for k in ("text_handle", "dimension_handle")):
        raise ValueError("Bind the saved numeric annotation")
    if "text_handle" in rule:
        e = selected(doc, rule["text_handle"], "TEXT") or selected(
            doc, rule["text_handle"], "MTEXT")
        if e is None or not visible(doc, e):
            return "FAIL", {**ev, "missing_or_hidden": "text_handle"}
        label = e.plain_text()
        ev.update(text_handle=e.dxf.handle, stored_text=label)
        match = re.fullmatch(
            re.escape(rule["prefix"]) + r'([+-]?[0-9]+(?:\.[0-9]+)?)' +
            re.escape(rule["suffix"]), label)
        passed = passed and bool(match) and abs(float(match[1]) -
                                                target) <= delta
    if mode in ("front", "plan"):
        ends = (p, q) if mode == "front" else (a, b)
        radians_tol = tol / max(ends[0].distance(ends[1]), tol)

        def bound_to_view(dim):
            if dim.dimtype != 5 or not dim.dxf.extrusion.isclose((0, 0, 1)):
                return False
            center = Vec2(dim.dxf.defpoint4)
            near = [i for i, v in enumerate(ends) if v.distance(center) <= tol]
            if not near:
                return False
            axis = (ends[1 - near[0]] - ends[near[0]]).normalize()
            rays = (Vec2(dim.dxf.defpoint2) - center,
                    Vec2(dim.dxf.defpoint3) - center)
            if min(v.magnitude for v in rays) <= tol:
                return False
            return any(
                abs(u.normalize().det(axis)) <= radians_tol and u.dot(axis) > 0
                and abs(v.y) <= tol for u, v in (rays, rays[::-1]))

        related = [
            d for d in doc.modelspace().query("DIMENSION") if bound_to_view(d)
        ]
        if "dimension_handle" in rule and not any(
                d.dxf.handle.upper() == rule["dimension_handle"].upper()
                for d in related):
            return "FAIL", {
                **ev, "reason":
                "Required three-point dimension not bound to the specified projected segment"
            }
        measurements = []
        for d in related:
            labels = [v.plain_text() for v in d.virtual_entities()
                      if v.dxftype() in ("TEXT", "MTEXT") and visible(doc, v, d.dxf.layer)]
            match = re.fullmatch(r'([0-9]+(?:\.[0-9]+)?)°',
                                 labels[0]) if len(labels) == 1 else None
            ok = (visible(doc, d) and d.dxf.get("text", "") in ("", "<>")
                  and bool(match) and abs(float(match[1]) - target) <= delta
                  and abs(d.get_measurement() - target) <= delta)
            measurements.append(
                dict(handle=d.dxf.handle,
                     native_degrees=d.get_measurement(),
                     stored_labels=labels,
                     passed=ok))
            passed = passed and ok
        ev["associated_native_dimensions"] = measurements
    elif "dimension_handle" in rule:
        return "NOT_TESTED", {
            **ev, "reason":
            "Native angular dimension binding requires a projected view"
        }
    return ("PASS" if passed else "FAIL"), ev


RULES = {
    **NATIVE_DIMENSION_RULES,
    "hole-grid": (hole_grid, CHECK_FIELDS["hole-grid"]),
    "path-outline": (path_measure, CHECK_FIELDS["path-outline"]),
    **{k: (primitive_measure, CHECK_FIELDS[k]) for k in ("line-set", "circular-arc")},
    "cut-clearance": (measure_clearance, CHECK_FIELDS["cut-clearance"]),
    **{kind: (curve_measure, CHECK_FIELDS[kind]) for kind in CURVES},
    "bolt-circle": (bolt_circle, CHECK_FIELDS["bolt-circle"]),
    "feature-size": (measured_dimension, CHECK_FIELDS["feature-size"]),
    "polyline-outline": (outline, CHECK_FIELDS["polyline-outline"]),
    **{kind: (measured_dimension, CHECK_FIELDS[kind]) for kind in ("linear-size","diameter-size")},
    "circle-pattern": (hole_group, CHECK_FIELDS["circle-pattern"]),
    "hatch-boundary": (hatch_polygon, CHECK_FIELDS["hatch-boundary"]),
    "projection-angle": (angle_evidence, CHECK_FIELDS["projection-angle"]),
}
