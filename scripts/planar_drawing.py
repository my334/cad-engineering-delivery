"""Native straight profiles and dimensioned XY drawings in model coordinates."""
import math

from ezdxf.math import Vec2, Vec3
from features import dimension_display, number, point, visible
from layer_geometry import isolated_layer, layer_result, same_loop
from native_dimensions import dimension_entity, saved_arrows


def xy_point(value):
    p = point(value)
    if p.z:
        raise ValueError("Expected an XY coordinate")
    return Vec2(p)


def point_segment_distance(p, a, b):
    v = b - a
    u = max(0., min(1., (p - a).dot(v) / v.dot(v)))
    return p.distance(a + v * u)


def simple_profile(vertices, tol):
    pts = [xy_point(p) for p in vertices]
    if len(pts) < 3:
        raise ValueError("Closed profile requires at least three vertices")
    edges = list(zip(pts, pts[1:] + pts[: 1]))
    if any(a.distance(b) <= 2 * tol for a, b in edges):
        raise ValueError("Zero or ambiguous profile edge")
    for i, (a, b) in enumerate(edges):
        c = pts[(i + 2) % len(pts)]
        if point_segment_distance(c, a, b) <= tol or point_segment_distance(a, b, c) <= tol:
            raise ValueError("Overlapping adjacent profile edges")
    # Sweep projected edge intervals. Disjoint edges need no distance or crossing test.
    axis = 0 if max(v.x for v in pts) - min(v.x for v in pts) >= max(v.y for v in pts) - min(v.y for v in pts) else 1
    other = 1 - axis
    boxes = sorted((min(a[axis], b[axis]), max(a[axis], b[axis]), i,
                    min(a[other], b[other]), max(a[other], b[other])) for i, (a, b) in enumerate(edges))
    active = []
    for low, high, i, bottom, top in boxes:
        a, b = edges[i]
        active = [box for box in active if box[0] >= low - tol]
        for _, j, lower, upper in active:
            if abs(i - j) in (1, len(edges) - 1) or upper < bottom - tol or lower > top + tol:
                continue
            c, d = edges[j]
            v, w = b - a, d - c
            crosses = v.det(c - a) * v.det(d - a) < 0 and w.det(a - c) * w.det(b - c) < 0
            if crosses or min(point_segment_distance(p, q, r) for p, q, r in
                              ((a, c, d), (b, c, d), (c, a, b), (d, a, b))) <= tol:
                raise ValueError("Self-intersecting or touching profile")
        active.append((high, i, bottom, top))
    return pts


def outline(doc, rule, tol, *, by_layer=None, indirect=None):
    layer = rule["layer"]
    wanted = simple_profile(rule["vertices"], tol)
    entities, error = isolated_layer(doc, layer, "LWPOLYLINE", by_layer)
    if error:
        return error
    if len(entities) != 1:
        return "FAIL", {"layer": layer, "count": len(entities), "expected_count": 1}
    e = entities[0]
    raw = e.get_points("xyseb")
    actual = [Vec2(x, y) for x, y, _, _, _ in raw]
    straight = all(start == end == bulge == 0 for _, _, start, end, bulge in raw)
    ok = (e.closed and straight and not e.dxf.const_width and not e.dxf.thickness
          and abs(e.dxf.elevation) <= tol and e.dxf.extrusion == Vec3(0, 0, 1)
          and visible(doc, e) and same_loop(wanted, actual, tol))
    if ok:
        try:
            simple_profile([list(p) for p in actual], tol)
        except ValueError:
            ok = False
    return layer_result(doc, layer, ok, dict(handle=e.dxf.handle, closed=e.closed,
        straight_zero_width=straight, vertices=[list(p) for p in actual]), indirect)


DIM_STYLE = dict(dimtxt=2, dimasz=1.5, dimlfac=1, dimzin=8, dimdec=8,
                 dimdsep=46, dimblk="", dimtsz=0, dimtad=1, dimgap=.5,
                 dimexe=1, dimexo=.6)


def linear_frame(rule):
    axis = rule["axis"]
    if axis not in ("X", "Y"):
        raise ValueError("Dimension axis must be X or Y")
    p, q = map(xy_point, rule["anchors"])
    pos = number(rule["line_position"], "dimension line position")
    along = Vec2(1, 0) if axis == "X" else Vec2(0, 1)
    base = Vec2(p.x, pos) if axis == "X" else Vec2(pos, p.y)
    return p, q, base, along


def draw_dimension(model, rule, frame=None):
    kw = dict(dimstyle="Standard", override=DIM_STYLE.copy(), dxfattribs={"layer": rule["layer"]})
    if rule["kind"] == "diameter-size":
        dim = model.add_diameter_dim(center=xy_point(rule["center"]), mpoint=xy_point(rule["rim"]), **kw)
    else:
        p, q, base, along = frame if frame is not None else linear_frame(rule)
        normal = along.orthogonal()
        p, q = sorted((p, q), key=along.dot)
        span = (q-p).dot(along)
        # Keep text at the original height, with outside arrows for crowded spans.
        style = kw["override"]
        label = f"{span:.8f}".rstrip("0").rstrip(".")
        if span <= style["dimtxt"] * len(label) + 2 * style["dimasz"]:
            style["dimtix"] = 1
            style["dimgap"] = style["dimexe"] + 0.4
            style["dimtad"] = 4 if min((p-base).dot(normal), (q-base).dot(normal)) > 0 else 1
        dim = model.add_linear_dim(base=base, p1=p, p2=q, angle=along.angle_deg, **kw)
    dim.render()


def saved_text_position(d, displayed, tips, outward, tol):
    labels = [e for e in displayed if e.dxftype() in ("TEXT", "MTEXT")]
    text_ok = (len(labels) == 1 and labels[0].dxf.insert.distance(d.dxf.text_midpoint) <= tol)
    if text_ok:
        scale = d.override().get("dimscale", 1)
        height = scale * d.override().get("dimtxt", 2.5)
        gap = scale * d.override().get("dimgap", 0)
        if outward is not None:
            # This recipe specifies a centered, above-line label. Compute its position
            # from the contracted dimension line; both DXF text locations can be stale.
            if d.override().get("dimtad", 1) == 4:
                projections = [(v - tips[0]).dot(outward) for v in (d.dxf.defpoint2, d.dxf.defpoint3)]
                if min(projections) < -tol:
                    return False
                outward = -outward
            label_position = tips[0].lerp(tips[1]) + outward * (height / 2 + gap)
            text_ok = labels[0].dxf.insert.distance(label_position) <= tol
        else:
            text_ok = min(labels[0].dxf.insert.distance(v) for v in tips) <= 4 * height + abs(gap) + tol
        text_ok = (text_ok and labels[0].dxftype() == "MTEXT" and
                   abs(labels[0].dxf.char_height - height) <= tol and height > tol)
    return text_ok


def measured_dimension(doc, rule, tol, *, by_layer=None, indirect=None, frame=None):
    layer = rule["layer"]
    entities, err = isolated_layer(doc, layer, "DIMENSION", by_layer)
    if err:
        return err
    if len(entities) != 1:
        return "FAIL", {"layer": layer, "count": len(entities), "expected_count": 1}
    linear = rule["kind"] != "diameter-size"
    d, err = dimension_entity(doc, entities[0].dxf.handle, 0 if linear else 3)
    if err:
        return err
    if frame is None and linear:
        frame = linear_frame(rule)
    target = (abs((frame[1]-frame[0]).dot(frame[3])) if rule["kind"] == "feature-size"
              else number(rule["measurement"], "size"))
    if target <= tol:
        raise ValueError("Expected a positive distinguishable dimension")
    normal = None
    if linear:
        a, b, base, along = frame
        p, q = Vec3(a), Vec3(b)
        normal = Vec3(along.orthogonal())
        tips = [v + normal * (Vec3(base)-v).dot(normal) for v in (p, q)]
        angle = along.angle_deg
        actual_anchors = [d.dxf.defpoint2, d.dxf.defpoint3]
        anchors_ok = min(max(a.distance(b) for a, b in zip(actual_anchors, order))
                         for order in ((p, q), (q, p))) <= tol
        angle_error = abs((d.dxf.angle - angle + 90)%180 - 90)
        ok = (anchors_ok and angle_error <= math.degrees(math.atan2(tol, target))
              and abs((d.dxf.defpoint-Vec3(base)).dot(normal)) <= tol
              and abs(d.dxf.defpoint.z) <= tol)
    else:
        p, q = Vec3(xy_point(rule["center"])), Vec3(xy_point(rule["rim"]))
        tips = [q, 2 * p - q]
        ok = (abs(2 * p.distance(q)-target) <= tol and
              max(min(t.distance(v) for v in (d.dxf.defpoint, d.dxf.defpoint4)) for t in tips) <= tol)
        # A diameter callout must actually refer to a visible hole on the specified layer.
        holes, err = isolated_layer(doc, rule["feature_layer"], "CIRCLE", by_layer)
        if err:
            return err
        matches = [h for h in holes if visible(doc, h) and h.dxf.extrusion == Vec3(0, 0, 1)
                   and h.dxf.center.distance(p) <= tol and abs(2 * h.dxf.radius - target) <= tol]
        ok = ok and len(matches) == 1
    graphics = list(d.virtual_entities())
    arrows = saved_arrows(graphics, 2)
    arrow_ok = arrows is not None and all(any(t.distance(v) <= tol for v in arrows) for t in tips)
    displayed = [e for e in graphics if e.dxftype() in ("LINE", "INSERT", "MTEXT", "TEXT")]
    lines = [e for e in displayed if e.dxftype() == "LINE"]
    # Check the saved linework as well as definition points and the cached text.
    along = (tips[1]-tips[0]).normalize() if tips[0].distance(tips[1]) > tol else Vec3()
    axis_line = any((e.dxf.end - e.dxf.start).magnitude > tol
                    and max((v - tips[0]).cross(along).magnitude for v in (e.dxf.start, e.dxf.end)) <= tol
                    for e in lines)
    text_ok = saved_text_position(d, displayed, tips, normal, tol)
    # A short line far along the same axis must not stand in for the dimension span.
    size = float(d.override().get("dimasz", 1)) * float(d.override().get("dimscale", 1))
    mid = tips[0].lerp(tips[1])
    span_ok = any(point_segment_distance(Vec2(mid), Vec2(e.dxf.start), Vec2(e.dxf.end)) <= tol
                  and all(min(Vec3(e.dxf.start).distance(v), Vec3(e.dxf.end).distance(v))
                          <= 1.01 * size + tol for v in tips)
                  for e in lines if e.dxf.start.distance(e.dxf.end) > tol)
    extensions_ok = True
    if linear:
        for anchor, tip in zip((p, q), tips):
            if anchor.distance(tip) <= tol:
                continue
            direction = (tip - anchor).normalize()
            extensions_ok &= any(
                all((v - anchor).cross(direction).magnitude <= tol for v in (e.dxf.start, e.dxf.end))
                and min((v - anchor).dot(direction) for v in (e.dxf.start, e.dxf.end)) <=
                    abs(d.override().get("dimexo", 0) * d.override().get("dimscale", 1)) + tol
                and max((v - tip).dot(direction) for v in (e.dxf.start, e.dxf.end)) >= -tol
                for e in lines)
    evidence = dict(handle=d.dxf.handle, arrow_tips=[list(a) for a in arrows or []],
                    arrow_locations_match=arrow_ok, dim_line_present=axis_line and span_ok,
                    extension_lines_match=extensions_ok, text_location_matches=text_ok)
    status, detail = dimension_display(d, target, tol, {} if linear else {"prefix": "Ø"},
        evidence, ok and arrow_ok and axis_line and span_ok and text_ok and extensions_ok
        and all(visible(doc, e) for e in displayed),
        graphics=graphics)
    if status != "PASS":
        return status, detail
    return layer_result(doc, layer, True, detail, indirect)
