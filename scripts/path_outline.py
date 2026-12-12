"""Closed planar profile with signed sweep at each departing vertex."""
import math
from ezdxf.math import ConstructionArc, ConstructionLine, Vec2, Vec3
from features import visible, number
from layer_geometry import isolated_layer, layer_result
from planar_drawing import point_segment_distance
from metrology import arc_record, compare_edges, native_edge


def geometry(vertices):
    if not isinstance(vertices, list) or len(vertices) < 3:
        raise ValueError("Expected at least three [x,y,signed_sweep_deg] vertices")
    pts = []
    for vertex in vertices:
        if not isinstance(vertex, (list,tuple)) or len(vertex) != 3:
            raise ValueError("Each vertex needs X, Y and signed sweep to next vertex")
        x, y, angle = [number(v, "vertex") for v in vertex]
        if abs(angle) >= 360:
            raise ValueError("Use abs(sweep) < 360 degrees")
        pts.append((Vec2(x,y),angle))
    for (p, angle), (q, _) in zip(pts, pts[1:]+pts[:1]):
        if p == q:
            raise ValueError("Repeated path vertex")
        edge = (ConstructionArc.from_2p_angle(p,q,abs(angle),angle>0) if angle else ConstructionLine(p,q))
        yield p,q,angle,edge


def path_edges(vertices):
    return [arc_record(edge.center, edge.radius, edge.start_angle, abs(angle)) if angle
            else dict(kind="line", a=list(p), b=list(q)) for p,q,angle,edge in geometry(vertices)]


def check_path(vertices, tol):
    edges = list(geometry(vertices))
    for i,(a,b,angle,u) in enumerate(edges):
        if a.distance(b) <= 2*tol:
            raise ValueError("Indistinguishable path endpoints")
        # Any vertex inside a non-incident edge also catches collinear retracing
        # and coincident arcs that have infinitely many intersection points.
        for j,(p,_,_,_) in enumerate(edges):
            if j in (i,(i+1)%len(edges)):
                continue
            if not angle:
                distance = point_segment_distance(p,a,b)
            else:
                v = p-u.center
                on_arc = (v.angle_deg-u.start_angle)%360 <= abs(angle)
                distance = (abs(v.magnitude-u.radius) if on_arc else min(p.distance(a),p.distance(b)))
            if distance <= tol:
                raise ValueError("Touching or overlapping path edges")
        for j,(c,d,turn,v) in enumerate(edges[:i]):
            if angle and turn:
                hits = u.intersect_arc(v)
            elif angle:
                hits = u.intersect_line(v)
            elif turn:
                hits = v.intersect_line(u)
            else:
                hit = u.intersect(v)
                hits = [] if hit is None else [hit]
            shared = a if i==j+1 else b if j==0 and i==len(edges)-1 else None
            if any(shared is None or shared.distance(hit)>tol for hit in hits):
                raise ValueError("Crossing path edges")
    return [(p.x,p.y,math.tan(math.radians(angle)/4)) for p,_,angle,_ in edges]


def path_measure(doc, rule, tol, *, by_layer=None, indirect=None):
    layer = rule["layer"]
    entities, err = isolated_layer(doc,layer,"LWPOLYLINE",by_layer)
    if err:
        return err
    if len(entities)!=1:
        return "FAIL", {"count":len(entities)}
    e = entities[0]
    if (not e.closed or not visible(doc,e) or e.dxf.thickness or e.dxf.const_width
            or abs(e.dxf.elevation)>tol or e.dxf.extrusion!=Vec3(0,0,1)
            or any(a or b for a,b in e.get_points("se"))):
        return "FAIL", {"reason":"Expected one visible closed zero-width XY path"}
    check_path(rule["vertices"],tol)
    try:
        check_path([[float(x),float(y),math.degrees(4*math.atan(b))] for x,y,b in e.get_points("xyb")],tol)
    except ValueError as exc:
        return "FAIL", {"reason":str(exc)}
    expected = path_edges(rule["vertices"])
    result = compare_edges(expected,[native_edge(edge) for edge in e.virtual_entities()],tol)
    return layer_result(doc,layer,result["passed"],result,indirect)
