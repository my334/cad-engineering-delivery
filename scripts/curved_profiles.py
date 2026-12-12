"""Editable rounded plate profiles, obround slots and pitch-circle patterns."""
import math

from ezdxf.math import Vec2, Vec3, arc_angle_span_deg
from features import number, visible
from layer_geometry import isolated_layer, layer_result
from planar_drawing import xy_point
from primitives import direction

CURVES = ("rounded-rectangle", "straight-slot")
QUARTER_BULGE = math.tan(math.pi / 8)


def rectangle_values(rule, tol):
    origin = xy_point(rule["origin"])
    width = number(rule["width"], "rectangle width")
    height = number(rule["height"], "rectangle height")
    radius = number(rule["radius"], "corner radius")
    if radius <= tol or min(width, height) - 2 * radius <= 2 * tol:
        raise ValueError("Four distinct straight sides and a positive corner radius required")
    return origin, width, height, radius


def slot_values(rule, tol):
    center = xy_point(rule["center"])
    length = number(rule["length"], "slot overall length")
    width = number(rule["width"], "slot width")
    angle = number(rule["angle_deg"], "slot angle") % 360
    if width <= 2 * tol or length - width <= 2 * tol:
        raise ValueError("Slot length is overall and must exceed width by more than two tolerances")
    return center, length, width, direction(angle)


def pitch_pattern(rule, tol):
    center = xy_point(rule["center"])
    pitch = number(rule["pitch_diameter"], "pitch diameter")
    bore = number(rule["hole_diameter"], "hole diameter")
    start = number(rule["start_deg"], "first hole angle") % 360
    count = rule["count"]
    if type(count) is not int or count < 2 or pitch <= 0 or bore <= 0:
        raise ValueError("Pitch circle needs a positive PCD, bore and at least two holes")
    if pitch * math.sin(math.pi / count) <= bore + 2 * tol:
        raise ValueError("Adjacent bores overlap or cannot be separated at the specified tolerance")
    return [center + direction(start + 360 * i / count) * (pitch / 2)
            for i in range(count)], bore


def draw_curve(model, rule, tol):
    if rule["kind"] == "rounded-rectangle":
        o, w, h, r = rectangle_values(rule, tol)
        # Walk counterclockwise; the bulge belongs to the departing vertex.
        path = [(r, 0, 0), (w-r, 0, QUARTER_BULGE), (w, r, 0), (w, h-r, QUARTER_BULGE),
                (w-r, h, 0), (r, h, QUARTER_BULGE), (0, h-r, 0), (0, r, QUARTER_BULGE)]
        vertices = [(o.x + x, o.y + y, bulge) for x, y, bulge in path]
    else:
        c, length, width, axis = slot_values(rule, tol)
        half_span = axis * ((length - width) / 2)
        offset = axis.orthogonal() * (width / 2)
        a, b = c - half_span, c + half_span
        vertices = [(p.x, p.y, bulge) for p, bulge in
                    ((a-offset, 0), (b-offset, 1), (b+offset, 0), (a+offset, 1))]
    return model.add_lwpolyline(vertices, format="xyb", close=True, dxfattribs={"layer": rule["layer"]})


def expected_sides(rule, tol):
    """Return straight endpoints and arc centers/outward bisectors in design coordinates."""
    if rule["kind"] == "rounded-rectangle":
        o, w, h, radius = rectangle_values(rule, tol)
        center = o + Vec2(w/2, h/2)
        hx, hy = w/2, h/2
        arcs = [(center + Vec2(sx*(hx-radius), sy*(hy-radius)), Vec2(sx, sy).normalize())
                for sx in (-1, 1) for sy in (-1, 1)]
        sides = [(center + Vec2(-hx+radius, sy*hy), center + Vec2(hx-radius, sy*hy))
                 for sy in (-1, 1)]
        sides.extend((center + Vec2(sx*hx, -hy+radius), center + Vec2(sx*hx, hy-radius))
                     for sx in (-1, 1))
        return sides, arcs, radius, 90
    c, length, width, axis = slot_values(rule, tol)
    radius = width/2
    ends = [c + axis * (sign * (length/2 - radius)) for sign in (-1, 1)]
    arcs = [(ends[0], -axis), (ends[1], axis)]
    sides = [tuple(p + axis.orthogonal() * (sign * radius) for p in ends) for sign in (-1, 1)]
    return sides, arcs, radius, 180


def curve_measure(doc, rule, tol, *, by_layer=None, indirect=None):
    layer = rule["layer"]
    entities, error = isolated_layer(doc, layer, "LWPOLYLINE", by_layer)
    if error:
        return error
    if len(entities) != 1:
        return "FAIL", {"layer": layer, "expected_count": 1, "count": len(entities)}
    e = entities[0]
    sides, arcs, radius, angle = expected_sides(rule, tol)
    segments = list(e.virtual_entities())
    ok = (e.closed and e.dxf.extrusion == Vec3(0, 0, 1) and abs(e.dxf.elevation) <= tol
          and not e.dxf.thickness and not e.dxf.const_width and visible(doc, e)
          and all(not (a or b) for a, b in e.get_points("se"))
          and len(e) == len(segments) == len(sides) + len(arcs))
    report = []
    for segment in segments:
        if segment.dxftype() == "LINE":
            a, b = Vec2(segment.dxf.start), Vec2(segment.dxf.end)
            matches = [i for i, (p, q) in enumerate(sides)
                       if min(max(a.distance(p), b.distance(q)), max(a.distance(q), b.distance(p))) <= tol]
            if len(matches) == 1:
                sides.pop(matches[0])
            report.append({"line": [list(a), list(b)]})
        elif segment.dxftype() == "ARC":
            s = segment.dxf
            center = Vec2(segment.ocs().to_wcs(s.center))
            span = arc_angle_span_deg(s.start_angle, s.end_angle)
            mid = Vec2(next(segment.vertices([s.start_angle + span/2])))
            # Check arc extent in length units and which side of the center actually bulges.
            matches = [i for i, (p, direction) in enumerate(arcs)
                       if center.distance(p) <= tol and abs(s.radius-radius) <= tol
                       and abs(math.radians(span-angle)) * radius <= tol
                       and mid.distance(p + direction * radius) <= tol]
            if len(matches) == 1:
                arcs.pop(matches[0])
            report.append({"center": list(center), "radius": s.radius, "sweep_deg": span, "mid": list(mid)})
        else:
            ok = False
    return layer_result(doc, layer, ok and not sides and not arcs,
                        {"handle": e.dxf.handle, "segments": report, "closed": e.closed}, indirect)


def feature_frame(rule, features, tol):
    """Dimension actual support points of a requested profile, without duplicated coordinates."""
    feature = features.get(rule["feature_layer"].casefold(), {})
    kind, quantity = feature.get("kind"), rule["quantity"]
    offset = number(rule["offset"], "signed outward offset")
    if abs(offset) <= tol:
        raise ValueError("An external feature dimension needs a distinguishable offset")
    side = 1 if offset > 0 else -1
    if kind == "rounded-rectangle" and quantity in ("width", "height"):
        o, w, h, radius = rectangle_values(feature,tol)
        c = o + Vec2(w/2, h/2)
        axis, span, depth = ((Vec2(1,0), w, h) if quantity == "width" else (Vec2(0,1), h, w))
        anchor_shift = depth/2 - radius
    elif kind == "straight-slot" and quantity in ("length", "width"):
        c, length, width, u = slot_values(feature,tol)
        axis, span, depth = ((u, length, width) if quantity == "length" else
                             (u.orthogonal(), width, length))
        # Slot orientation is modulo 180. Choose a stable readable dimension-line direction.
        if axis.x < -1e-12 or (abs(axis.x) <= 1e-12 and axis.y < 0):
            axis = -axis
        anchor_shift = 0 if quantity == "length" else (length-width)/2
    else:
        raise ValueError("feature-size needs a declared rounded-rectangle width/height or straight-slot length/width")
    normal = axis.orthogonal()
    mid = c + normal * (side * anchor_shift)
    base = c + normal * (side * depth/2 + offset)
    return mid - axis*(span/2), mid + axis*(span/2), base, axis
