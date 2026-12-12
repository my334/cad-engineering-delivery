"""Planar order primitives. All coordinates in model units, angles CCW in degrees."""
import math

from ezdxf.math import Vec2, Vec3
from features import number, visible
from layer_geometry import isolated_layer, layer_result
from planar_drawing import xy_point

LINE_TYPES = {"CONTINUOUS", "DASHED", "CENTER", "DASHDOT", "DOT", "PHANTOM"}


def direction(degrees):
    # Reduce around the nearest quadrant. Keep axis-aligned offsets exactly zero.
    angle = math.remainder(number(degrees, "angle"), 360)
    quadrant = round(angle / 90)
    delta = math.radians(angle - 90 * quadrant)
    x, y = math.cos(delta), math.sin(delta)
    return Vec2(((x, y), (-y, x), (-x, -y), (y, -x))[quadrant % 4])


def grid_pattern(rule, tol):
    origin = xy_point(rule["origin"])
    cols, rows = rule["columns"], rule["rows"]
    if any(type(v) is not int or v < 1 for v in (cols, rows)):
        raise ValueError("Grid requires positive integer columns and rows")
    dx, dy = [number(rule[k], k) for k in ("pitch_x", "pitch_y")]
    diameter = number(rule["diameter"], "diameter")
    if diameter <= 0 or min(dx, dy) < 0 or any(n > 1 and pitch <= diameter + 2*tol
                                               for n, pitch in ((cols, dx), (rows, dy))):
        raise ValueError("Check grid pitch and bore diameter for separation")
    u = direction(rule["angle_deg"])
    v = u.orthogonal()
    return [origin + u*(i*dx) + v*(j*dy) for j in range(rows) for i in range(cols)], diameter


def arc_values(rule, tol):
    center = xy_point(rule["center"])
    r = number(rule["radius"], "radius")
    start = number(rule["start_deg"], "start angle") % 360
    sweep = number(rule["sweep_deg"], "arc sweep")
    if not 0 < sweep < 360 or r <= tol or 2*r*math.sin(math.radians(sweep/2)) <= 2*tol:
        raise ValueError("Expected a positive CCW arc with distinct endpoints")
    return center, r, start, sweep


def lines(rule, tol):
    if not isinstance(rule["segments"], list) or not rule["segments"]:
        raise ValueError("Expected nonempty segment list")
    if rule["linetype"].upper() not in LINE_TYPES:
        raise ValueError("Unknown line type")
    pairs = [tuple(map(xy_point, s)) for s in rule["segments"]]
    if any(a.distance(b) <= 2*tol for a, b in pairs):
        raise ValueError("Degenerate segment")
    if len(set(frozenset(pair) for pair in pairs)) != len(pairs):
        raise ValueError("Duplicate segment")
    return pairs


def draw_primitive(model, rule, tol):
    attrs = {"layer": rule["layer"]}
    if rule["kind"] == "line-set":
        for a, b in lines(rule, tol):
            model.add_line(a, b, dxfattribs=attrs)
        model.doc.layers.get(rule["layer"]).dxf.linetype = rule["linetype"].upper()
    else:
        c, r, start, sweep = arc_values(rule, tol)
        model.add_arc(c, r, start, start+sweep, dxfattribs=attrs)


def primitive_measure(doc, rule, tol, *, by_layer=None, indirect=None):
    from metrology import compare_edges, native_edge, arc_record
    name = rule["layer"]
    linear = rule["kind"] == "line-set"
    entities, err = isolated_layer(doc, name, "LINE" if linear else "ARC", by_layer)
    if err:
        return err
    if not entities:
        return "FAIL", {"missing_layer_or_empty": name}
    if any(not visible(doc, e) or e.dxf.thickness or e.dxf.extrusion != Vec3(0, 0, 1)
           for e in entities):
        return "FAIL", {"reason": "Expected visible flat XY geometry"}
    if linear:
        expected = [dict(kind="line", a=list(a), b=list(b)) for a,b in lines(rule, tol)]
        style = rule["linetype"].upper()
        if (doc.layers.get(name).dxf.linetype.upper() != style or style not in doc.linetypes
                or any(e.dxf.linetype.upper() not in ("BYLAYER", style) for e in entities)):
            return "FAIL", {"expected_linetype": style}
    else:
        c, r, start, sweep = arc_values(rule, tol)
        expected = [arc_record(c, r, start, sweep)]
    evidence = compare_edges(expected, [native_edge(e) for e in entities], tol)
    return layer_result(doc, name, evidence["passed"], evidence, indirect)
