"""Compare nominal analytic edges to unordered readings from DXF, FreeCAD or STEP."""
from collections import defaultdict, deque
import math

from ezdxf.math import Vec2, arc_angle_span_deg
from primitives import direction

SHAPES = {"circle-pattern", "bolt-circle", "hole-grid", "straight-slot", "rounded-rectangle",
          "polyline-outline", "path-outline", "line-set", "circular-arc"}


def arc_record(c, r, start, sweep):
    return dict(kind="arc", center=list(c), radius=r, sweep=abs(sweep),
                a=list(c + direction(start)*r), b=list(c + direction(start+sweep)*r),
                mid=list(c + direction(start + sweep/2)*r))


def nominal(rule):
    """Construct test points using design datums, independently of saved bulges."""
    k = rule["kind"]
    if k in ("circle-pattern", "bolt-circle", "hole-grid"):
        if k == "circle-pattern":
            centers = rule["centers"]
        elif k == "bolt-circle":
            c, n = Vec2(rule["center"]), rule["count"]
            centers = [c + direction(rule["start_deg"] % 360 + 360*i/n)*(rule["pitch_diameter"]/2)
                       for i in range(n)]
        else:
            c, axis = Vec2(rule["origin"]), direction(rule["angle_deg"])
            centers = [c + axis*(i*rule["pitch_x"]) + axis.orthogonal()*(j*rule["pitch_y"])
                       for j in range(rule["rows"]) for i in range(rule["columns"])]
        diameter = rule["hole_diameter"] if k == "bolt-circle" else rule["diameter"]
        return [dict(kind="circle", center=list(p)[:2], radius=diameter/2) for p in centers]
    if k == "circular-arc":
        return [arc_record(Vec2(rule["center"]), rule["radius"], rule["start_deg"] % 360, rule["sweep_deg"])]
    if k == "rounded-rectangle":
        x, y = rule["origin"][:2]
        w, h, r = rule["width"], rule["height"], rule["radius"]
        corners = [(x+w-r, y+h-r), (x+r, y+h-r), (x+r, y+r), (x+w-r, y+r)]
        arcs = [arc_record(Vec2(c), r, i*90, 90) for i, c in enumerate(corners)]
    elif k == "straight-slot":
        angle = rule["angle_deg"] % 360
        c, r = Vec2(rule["center"]), rule["width"]/2
        half = direction(angle)*(rule["length"]/2-r)
        arcs = [arc_record(c+half, r, angle-90, 180), arc_record(c-half, r, angle+90, 180)]
    elif k == "path-outline":
        from path_outline import path_edges
        return path_edges(rule["vertices"])
    elif k in ("polyline-outline", "hatch-boundary", "line-set"):
        if k == "line-set":
            pairs = rule["segments"]
        else:
            p = rule["vertices"]
            pairs = zip(p, p[1:]+p[:1])
        return [dict(kind="line", a=list(a)[:2], b=list(b)[:2]) for a,b in pairs]
    else:
        raise ValueError("No nominal geometry for " + k)
    return arcs + [dict(kind="line", a=a["b"], b=b["a"]) for a,b in zip(arcs, arcs[1:]+arcs[:1])]


def native_edge(e):
    def xy(v):
        if not all(map(math.isfinite, v)):
            raise ValueError("Non-finite edge coordinates")
        return list(v)[:2]
    if e.dxftype() == "LINE":
        return dict(kind="line", a=xy(e.dxf.start), b=xy(e.dxf.end),
                    z_error=max(abs(e.dxf.start.z), abs(e.dxf.end.z)))
    if e.dxftype() not in ("CIRCLE", "ARC"):
        raise ValueError("Unsupported edge " + e.dxftype())
    c = e.ocs().to_wcs(e.dxf.center)
    result = dict(kind=e.dxftype().lower(), center=xy(c), radius=e.dxf.radius, z_error=abs(c.z))
    if e.dxftype() == "ARC":
        span = arc_angle_span_deg(e.dxf.start_angle, e.dxf.end_angle)
        mid = next(e.vertices([e.dxf.start_angle + span/2]))
        result.update(a=xy(e.start_point), b=xy(e.end_point), sweep=span, mid=xy(mid))
    return result


def deviation(p, q):
    """Worst linear residual in drawing units. Orientation of storage is immaterial."""
    errors = [q.get("z_error", 0)]
    if p["kind"] != "circle":
        errors.append(min(max(math.dist(p["a"], q[i]), math.dist(p["b"], q[j]))
                          for i,j in (("a","b"), ("b","a"))))
        errors.append(abs(math.dist(p["a"], p["b"]) - math.dist(q["a"], q["b"])))
    if p["kind"] != "line":
        errors.extend([math.dist(p["center"], q["center"]), 2*abs(p["radius"]-q["radius"])])
    if p["kind"] == "arc":
        errors.extend([math.dist(p["mid"], q["mid"]), p["radius"]*math.radians(abs(p["sweep"]-q["sweep"]))])
    if not all(map(math.isfinite, errors)):
        raise ValueError("Non-finite geometric error")
    return max(errors)


def compare_edges(expected, actual, tol):
    """Sparse bipartite matching so one edge cannot satisfy two requirements."""
    if not expected or not math.isfinite(tol) or tol <= 0:
        raise ValueError("Expected nonempty edge set and representable positive tolerance")
    def cells(edge):
        for point in ([edge["center"]] if "center" in edge else [edge["a"], edge["b"]]):
            yield (edge["kind"], *(math.floor(x/tol) for x in point))
    buckets = defaultdict(set)
    for j, q in enumerate(actual):
        for key in cells(q):
            buckets[key].add(j)
    choices = []
    failed = []
    owner, matched = {}, {}
    for i, p in enumerate(expected):
        kind, x, y = next(cells(p))
        indices = set()
        for a in (x-1, x, x+1):
            for b in (y-1, y, y+1):
                indices.update(buckets.get((kind,a,b), ()))
        choices.append(sorted((error,j) for j in indices if (error := deviation(p, actual[j])) <= tol))
        queue, seen, prev = deque([i]), {i}, {}
        while queue:
            pos = queue.popleft()
            for error, j in choices[pos]:
                if j in prev:
                    continue
                prev[j] = pos
                if j not in owner:
                    while j is not None:
                        k = prev[j]
                        owner[j] = k
                        old = matched.get(k)
                        matched[k] = j
                        j = old
                    queue.clear()
                    break
                if owner[j] not in seen:
                    seen.add(owner[j])
                    queue.append(owner[j])
        if i not in matched:
            failed.append(i)
    errors = [(deviation(expected[i], actual[j]),i) for i,j in matched.items()]
    worst, index = max(errors, default=(None, None))
    result = dict(passed=not failed and len(expected)==len(actual), tolerance=tol,
                  expected_count=len(expected), actual_count=len(actual), matched=len(matched),
                  max_matched_error=worst, worst_matched_index=index, missing_indices=failed,
                  extra_indices=sorted(set(range(len(actual)))-owner.keys()))
    if failed:
        p = expected[failed[0]]
        nearest = min(((deviation(p, q),j) for j,q in enumerate(actual) if q["kind"] == p["kind"]), default=None)
        result.update(first_missing=p, nearest_error=nearest[0] if nearest else None,
                      nearest_reading=actual[nearest[1]] if nearest else None)
    return result


def precision_audit(doc, rules, tolerance):
    """Additional numerical check for newly generated geometry only."""
    goal = tolerance / 1000
    by_layer = defaultdict(list)
    for e in doc.modelspace():
        by_layer[e.dxf.layer.casefold()].append(e)
    groups, excluded = [], []
    if goal <= 0:
        raise ValueError("Numerical target underflow. Review units and tolerance.")
    for rule in rules:
        if rule["kind"] not in SHAPES | {"hatch-boundary"}:
            excluded.append(rule["id"])
            continue
        actual = []
        for e in by_layer[rule["layer"].casefold()]:
            if e.dxftype() == "LWPOLYLINE":
                actual.extend(native_edge(edge) for edge in e.virtual_entities())
            elif e.dxftype() == "HATCH":
                v = [list(p[:2]) for p in e.paths[0].vertices]
                actual.extend(dict(kind="line", a=a, b=b) for a,b in zip(v, v[1:]+v[:1]))
            else:
                actual.append(native_edge(e))
        expectations = nominal(rule)
        resolution = max(math.ulp(float(v)) for edge in expectations
                         for key in ("a","b","mid","center") for v in edge.get(key,()))
        if resolution/2 > goal:
            raise ValueError(f"{rule['id']}: model coordinate resolution {resolution:g} exceeds numerical budget. "
                             "Use a local datum before generating the drawing.")
        measurements = compare_edges(expectations, actual, goal)
        measurements["coordinate_resolution"] = resolution
        groups.append(dict(id=rule["id"], layer=rule["layer"], **measurements))
    return dict(status=("NOT_APPLICABLE" if not groups else
                        "PASS" if all(g["passed"] for g in groups) else "FAIL"),
                project_tolerance=tolerance, numerical_target=goal, units=doc.units,
                scope="new order geometry only, excluding dimension graphics and relational rules",
                excluded_checks=excluded, groups=groups,
                max_matched_error=max((g["max_matched_error"] for g in groups
                                       if g["max_matched_error"] is not None), default=None))
