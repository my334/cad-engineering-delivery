"""Read native XY-model features; unsupported representations remain reviewable."""
import math
import re
from ezdxf.math import Vec2
from features import number, point, selected
from native_dimensions import RULES as NATIVE_DIMENSION_RULES


def visible(doc, entity):
    layer = doc.layers.get(entity.dxf.layer)
    return not (layer.is_off() or layer.is_frozen()
                or entity.dxf.get("invisible", 0))


def xy(value):
    p = point(value)
    if p.z:
        raise ValueError("Expected a 2D coordinate")
    return Vec2(p)


def isolated_layer(doc, name, kind):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing dedicated layer")
    entities = [
        e for e in doc.modelspace()
        if e.dxf.layer.casefold() == name.casefold()
    ]
    unsupported = sorted(
        {e.dxftype()
         for e in entities if e.dxftype() != kind})
    if unsupported:
        return [], ("NOT_TESTED", {
            "layer": name,
            "unsupported_entities": unsupported
        })
    return entities, None


def hole_group(doc, rule, tol):
    expected = [(xy(c), number(rule["diameter"], "diameter"))
                for c in rule["centers"]]
    if not expected or expected[0][1] <= 0:
        raise ValueError("At least one hole and a positive diameter required")
    for n, (center, _) in enumerate(expected):
        if any(center.distance(other) <= 2 * tol for other, _ in expected[:n]):
            raise ValueError("Ambiguous expected centers")
    circles, error = isolated_layer(doc, rule["layer"], "CIRCLE")
    if error:
        return error
    observed = []
    for e in circles:
        if not e.dxf.extrusion.isclose((0, 0, 1)) or abs(e.dxf.center.z) > tol:
            return "NOT_TESTED", {
                "handle": e.dxf.handle,
                "reason": "Non-XY hole"
            }
        observed.append(
            dict(handle=e.dxf.handle,
                 center=list(Vec2(e.dxf.center)),
                 diameter=2 * e.dxf.radius,
                 visible=visible(doc, e)))
    readings = []
    used = set()
    for center, diameter in expected:
        matches = [o for o in observed if center.distance(o["center"]) <= tol]
        ok = len(matches) == 1 and abs(
            matches[0]["diameter"] - diameter) <= tol and matches[0]["visible"]
        used.update(o["handle"] for o in matches)
        readings.append(
            dict(expected_center=list(center),
                 expected_diameter=diameter,
                 matches=matches,
                 passed=ok))
    extra = [o for o in observed if o["handle"] not in used]
    passed = all(r["passed"] for r in readings) and not extra
    return ("PASS" if passed else "FAIL"), dict(holes=readings,
                                                unexpected=extra,
                                                count=len(circles))


def same_loop(a, b, tol):
    if len(a) != len(b):
        return False
    for seq in (b, list(reversed(b))):
        for i, first in enumerate(seq):
            if a[0].distance(first) <= tol and all(
                    p.distance(seq[(i + k) % len(seq)]) <= tol
                    for k, p in enumerate(a)):
                return True
    return False


def hatch_polygon(doc, rule, tol):
    points = [xy(p) for p in rule["vertices"]]
    from ezdxf.math import is_convex_polygon_2d
    if len(points) < 3 or len(
            set(points)) != len(points) or not is_convex_polygon_2d(
                points, strict=True):
        raise ValueError("Expected a simple strictly convex polygon")
    # Reject star polygons: strict convexity also requires each edge to support all vertices on one side.
    for i, a in enumerate(points):
        b = points[(i + 1) % len(points)]
        cross = [(b - a).det(p - a) for k, p in enumerate(points)
                 if k not in (i, (i + 1) % len(points))]
        if min(cross) <= 0 <= max(cross):
            raise ValueError(
                "Polygon crosses itself or has collinear vertices")
    es, error = isolated_layer(doc, rule["layer"], "HATCH")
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
    return ("PASS" if passed else "FAIL"), dict(
        handle=h.dxf.handle,
        expected_vertices=[list(v) for v in points],
        actual_vertices=[list(v) for v in actual],
        closed=closed,
        expected_pattern=pattern,
        actual_pattern=actual_pattern)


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
            labels = [
                v.plain_text() for v in d.virtual_entities()
                if v.dxftype() in ("TEXT", "MTEXT")
            ]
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
    **NATIVE_DIMENSION_RULES, "circle-pattern":
    (hole_group, {"layer", "centers", "diameter"}),
    "hatch-boundary": (hatch_polygon, {"layer", "vertices", "pattern"}),
    "projection-angle": (angle_evidence, {
        "front_handle", "plan_handle", "mode", "degrees", "tolerance_deg",
        "text_handle", "prefix", "suffix", "dimension_handle"
    })
}
