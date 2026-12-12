"""Minimum material between round cuts and a rounded or polygonal profile, in drawing units."""
from dataclasses import dataclass
import math

from ezdxf.math import Vec2, Vec3, is_point_in_polygon_2d
from curved_profiles import curve_measure, pitch_pattern, rectangle_values, slot_values
from features import number, visible
from layer_geometry import isolated_layer
from planar_drawing import xy_point, simple_profile, outline
from primitives import grid_pattern


@dataclass(frozen=True)
class Cut:
    name: str
    a: Vec2
    b: Vec2
    radius: float


def references(rule, tol):
    outer, layers = rule["boundary_layer"], rule["cut_layers"]
    if (not isinstance(outer, str) or not outer.strip() or not isinstance(layers, list)
            or not layers or any(not isinstance(s, str) or not s.strip() for s in layers)):
        raise ValueError("Specify a boundary layer and a nonempty list of cut layers")
    names = [outer.casefold(), *(s.casefold() for s in layers)]
    if len(set(names)) != len(names) or number(rule["minimum"], "minimum material") <= tol:
        raise ValueError("Clearance requires distinct layers and a minimum greater than the drawing tolerance")
    return names[0], names[1:]


def spine_distance(p, a, b):
    delta = b - a
    if a == b:
        return p.distance(a)
    t = max(0., min(1., (p-a).dot(delta) / delta.dot(delta)))
    return p.distance(a + t*delta)


def gap(first, second):
    a, b, c, d = first.a, first.b, second.a, second.b
    v, w = b-a, d-c
    cross = v.det(w)
    if cross and 0 <= (c-a).det(w)/cross <= 1 and 0 <= (c-a).det(v)/cross <= 1:
        distance = 0.
    else:
        distance = min(spine_distance(a, c, d), spine_distance(b, c, d),
                       spine_distance(c, a, b), spine_distance(d, a, b))
    return distance - first.radius - second.radius


def boundary_gap(rectangle, cuts, rule, tol):
    if isinstance(rectangle, list):
        # Test the complete capsule spine, including a slot spanning a concave notch.
        edges = [Cut(f"{rule['boundary_layer']}[{i}]", p, q, 0)
                 for i,(p,q) in enumerate(zip(rectangle, rectangle[1:]+rectangle[:1]))]
        def separation(cut):
            distance, name = min((gap(cut,edge), edge.name) for edge in edges)
            if any(is_point_in_polygon_2d(p,rectangle,abs_tol=tol) != 1 for p in (cut.a,cut.b)):
                distance = -abs(distance + cut.radius) - cut.radius
            return distance, (name,cut.name)
        return min(map(separation,cuts))

    origin, width, height, radius = rectangle
    center = origin + Vec2(width / 2, height / 2)

    def inward_distance(p):
        dx = abs(p.x-center.x) - (width/2-radius)
        dy = abs(p.y-center.y) - (height/2-radius)
        return radius - math.hypot(max(dx, 0.), max(dy, 0.)) - min(max(dx, dy), 0.)

    # The rounded rectangle and its inward offsets are convex: the minimum for
    # a straight capsule spine is attained at an endpoint.
    return min((min(inward_distance(c.a), inward_distance(c.b))-c.radius,
                (rule["boundary_layer"], c.name)) for c in cuts)


def evaluate(rectangle, cuts, rule, tol):
    best, pair = boundary_gap(rectangle,cuts,rule,tol)
    boxes = sorted(((min(c.a.x,c.b.x)-c.radius, max(c.a.x,c.b.x)+c.radius, i)
                    for i,c in enumerate(cuts)))
    active = []
    for left, right, i in boxes:
        # A negative gap represents penetration: overlapping X intervals still need checking.
        active = [(x,j) for x,j in active if x + max(best,0.) >= left]
        for _,j in active:
            value = gap(cuts[i], cuts[j])
            if value < best:
                best, pair = value, (cuts[i].name, cuts[j].name)
        active.append((right,i))
    return ("PASS" if best + tol >= rule["minimum"] else "FAIL"), {
        "minimum_required": rule["minimum"], "measured_minimum": best,
        "closest_features": list(pair), "cuts": len(cuts)}


def check_design(rules, tol):
    by_layer = {r["layer"].casefold():r for r in rules if isinstance(r.get("layer"), str)}
    for rule in rules:
        if rule["kind"] != "cut-clearance":
            continue
        outside, names = references(rule,tol)
        outer = by_layer.get(outside, {})
        if outer.get("kind") == "rounded-rectangle":
            boundary = rectangle_values(outer,tol)
        elif outer.get("kind") == "polyline-outline":
            boundary = simple_profile(outer["vertices"],tol)
        else:
            raise ValueError("cut-clearance needs a rounded-rectangle or polyline-outline boundary")
        cuts = []
        for key in names:
            r = by_layer.get(key, {})
            if r.get("kind") == "straight-slot":
                center, length, width, axis = slot_values(r,tol)
                half = axis * ((length-width)/2)
                cuts.append(Cut(key, center-half, center+half, width/2))
            elif r.get("kind") in ("circle-pattern","bolt-circle","hole-grid"):
                if r["kind"] == "hole-grid":
                    centers, diameter = grid_pattern(r,tol)
                elif r["kind"] == "bolt-circle":
                    centers, diameter = pitch_pattern(r,tol)
                else:
                    centers, diameter = list(map(xy_point,r["centers"])), number(r["diameter"],"diameter")
                if not centers or diameter <= 0:
                    raise ValueError("Clearance needs a nonempty group of positive bores")
                cuts.extend(Cut(f"{key}[{i}]",p,p,diameter/2) for i,p in enumerate(centers))
            else:
                raise ValueError("Unknown or unsupported cut layer: " + key)
        state, detail = evaluate(boundary, cuts,rule,tol)
        if state != "PASS":
            raise ValueError(f"{rule['id']}: {detail}")


def measure_clearance(doc, rule, tol, *, by_layer, indirect):
    outer, names = references(rule,tol)
    layers = [outer, *names]
    if indirect.get(None) or any(indirect.get(s) for s in layers):
        return "NOT_TESTED", {"reason":"Clearance requires direct native contours without placed blocks"}
    shapes, err = isolated_layer(doc, outer, "LWPOLYLINE", by_layer)
    if err:
        return err
    if len(shapes) != 1:
        return "FAIL", {"boundary_count":len(shapes)}
    poly = shapes[0]
    pts = poly.get_points("xy")
    arcs = [e for e in poly.virtual_entities() if e.dxftype() == "ARC"]
    if not arcs:
        vertices = [list(map(float,p)) for p in pts]
        boundary = simple_profile(vertices,tol)
        state, detail = outline(doc,dict(layer=outer,vertices=vertices),tol,by_layer=by_layer,indirect=indirect)
    elif len(arcs)==4:
        x,y = zip(*[(float(x), float(y)) for x,y in pts])
        exterior = dict(kind="rounded-rectangle", layer=outer, origin=[min(x),min(y)],
                        width=max(x)-min(x), height=max(y)-min(y), radius=arcs[0].dxf.radius)
        boundary = rectangle_values(exterior,tol)
        state, detail = curve_measure(doc,exterior,tol,by_layer=by_layer,indirect=indirect)
    else:
        return "NOT_TESTED", {"reason":"Expected a straight or four-fillet exterior"}
    if state != "PASS":
        return state,detail
    cuts = []
    for key in names:
        group = by_layer.get(key, ())
        if not group:
            return "FAIL", {"missing":key}
        for e in group:
            if not visible(doc,e):
                return "FAIL", {"hidden_cut":e.dxf.handle}
            if e.dxftype() == "CIRCLE":
                if (e.dxf.extrusion != Vec3(0,0,1) or abs(e.dxf.center.z)>tol
                        or e.dxf.radius <= 0 or e.dxf.thickness):
                    return "NOT_TESTED", {"reason":"Expected a planar circle", "handle":e.dxf.handle}
                p = Vec2(e.dxf.center)
                cuts.append(Cut(f"{key}#{e.dxf.handle}",p,p,e.dxf.radius))
            elif e.dxftype() == "LWPOLYLINE" and len(group) == 1:
                ends = [v for v in e.virtual_entities() if v.dxftype() == "ARC"]
                if len(ends) != 2:
                    return "NOT_TESTED", {"reason":"Expected a two-cap obround", "handle":e.dxf.handle}
                a,b = [Vec2(v.ocs().to_wcs(v.dxf.center)) for v in ends]
                r = ends[0].dxf.radius
                slot = dict(kind="straight-slot", layer=key, center=list(a.lerp(b)),
                            width=2*r, length=a.distance(b)+2*r, angle_deg=(b-a).angle_deg)
                state, detail = curve_measure(doc,slot,tol,by_layer=by_layer,indirect=indirect)
                if state != "PASS":
                    return state,detail
                cuts.append(Cut(f"{key}#{e.dxf.handle}",a,b,r))
            else:
                return "NOT_TESTED", {"reason":"Unsupported cut geometry", "layer":key}
    return evaluate(boundary,cuts,rule,tol)
