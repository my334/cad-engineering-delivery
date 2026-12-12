"""Optional constant-thickness solid from a closed order with explicit through cuts."""
import math
from metrology import compare_edges, nominal
from service_job import number


def profile_area(rule):
    if rule["kind"] == "rounded-rectangle":
        return rule["width"]*rule["height"] - (4-math.pi)*rule["radius"]**2
    if rule["kind"] == "straight-slot":
        w = rule["width"]
        return (rule["length"]-w)*w + math.pi*(w/2)**2
    if rule["kind"] == "polyline-outline":
        points = rule["vertices"]
        x, y = points[0][:2]
        return abs(math.fsum((a[0]-x)*(b[1]-y)-(a[1]-y)*(b[0]-x)
                             for a,b in zip(points,points[1:]+points[:1])))/2
    return math.fsum(math.pi*edge["radius"]**2 for edge in nominal(rule))


def plate_design(order):
    rules = [r for req in order["requirements"] for r in req["checks"]]
    outlines = [r for r in rules if r["kind"] in ("rounded-rectangle","polyline-outline")]
    cuts = [r for r in rules if r["kind"] in ("straight-slot","circle-pattern","bolt-circle","hole-grid")]
    clearances = [r for r in rules if r["kind"] == "cut-clearance"]
    if (order["units"] != 4 or order.get("scope") != "complete-modelspace" or len(outlines)!=1
            or any(r["kind"] not in {"feature-size","linear-size","diameter-size","cut-clearance"}
                   and r not in outlines + cuts for r in rules)):
        raise ValueError("STEP requires a complete mm order with one straight or rounded exterior and only through cuts")
    outer = outlines[0]
    names = {r["layer"].casefold() for r in cuts}
    if cuts and not any(r["boundary_layer"].casefold() == outer["layer"].casefold()
                        and {n.casefold() for n in r["cut_layers"]} == names for r in clearances):
        raise ValueError("STEP requires one cut-clearance covering all through cuts")
    area = profile_area(outer) - math.fsum(map(profile_area,cuts))
    if not math.isfinite(area) or area <= 0:
        raise ValueError("Invalid net section area")
    return [outer, *cuts], area


def read_edge(edge, z):
    start, end, mid = edge.startPoint(), edge.endPoint(), edge.positionAt(0.5)
    result = dict(a=[start.x,start.y], b=[end.x,end.y], mid=[mid.x,mid.y],
                  z_error=max(abs(p.z-z) for p in (start,end,mid)))
    if edge.geomType()=="LINE":
        return dict(kind="line", **result)
    if edge.geomType()!="CIRCLE":
        raise ValueError("Expected only circular and straight STEP edges")
    center, radius = edge.arcCenter(), edge.radius()
    return dict(kind="circle" if edge.IsClosed() else "arc", radius=radius,
                center=[center.x,center.y], sweep=math.degrees(edge.Length()/radius), **result)


def verify_step(path, order, thickness):
    import cadquery as cq
    shapes, area = plate_design(order)
    expected = [e for s in shapes for e in nominal(s)]
    body = cq.importers.importStep(str(path))
    solids = body.solids().vals()
    if len(solids)!=1 or not solids[0].isValid() or len(body.vals())!=1 or not body.val().isValid():
        raise ValueError("Reopened STEP must contain one valid solid")
    solid = solids[0]
    bounds = solid.BoundingBox()
    tol = order["geometry_tolerance"]
    volume = solid.Volume()
    faces = {}
    for name, selector, z in (("bottom","<Z",0),("top",">Z",thickness)):
        caps = body.faces(selector).vals()
        if len(caps)!=1 or caps[0].geomType()!="PLANE":
            raise ValueError(f"Expected one planar {name} face")
        readings = [read_edge(e,z) for e in caps[0].Edges()]
        result = compare_edges(expected,readings,tol)
        faces[name] = dict(**result,area_mm2=caps[0].Area())
    # Fixed relative volume/area check supplements the per-edge length limits.
    passed = (all(f["passed"] and math.isclose(f["area_mm2"],area,rel_tol=1e-8) for f in faces.values())
              and abs(bounds.zmin)<=tol and abs(bounds.zmax-thickness)<=tol
              and abs(bounds.zlen-thickness)<=tol and math.isclose(volume,area*thickness,rel_tol=1e-8))
    return dict(status="PASS" if passed else "FAIL", cadquery=cq.__version__, valid_solids=1,
                thickness_mm=thickness, measured_thickness_mm=bounds.zlen, z_min_mm=bounds.zmin,
                z_max_mm=bounds.zmax, nominal_area_mm2=area, nominal_volume_mm3=area*thickness,
                measured_volume_mm3=volume, relative_tolerance=1e-8, faces=faces,
                scope="constant thickness, all listed cuts through, from z=0 towards +Z")


def build_step(dxf, path, order, thickness):
    import cadquery as cq
    if number(thickness,"STEP thickness") <= order["geometry_tolerance"]:
        raise ValueError("STEP thickness must exceed geometry tolerance in mm")
    shapes, _ = plate_design(order)
    wires = cq.importers.importDXF(str(dxf),include=[s["layer"] for s in shapes]).wires()
    body = wires.toPending().extrude(thickness)
    if len(body.solids().vals())!=1 or not body.val().isValid():
        raise ValueError("DXF did not yield one valid solid")
    body.val().exportStep(str(path))
    return verify_step(path, order, thickness)
