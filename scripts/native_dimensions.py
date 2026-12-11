"""Read and construct planar native radius and directed three-point angular dimensions."""
import math

from ezdxf import bbox
from ezdxf.math import Vec3, arc_angle_span_deg

from service_job import CHECK_FIELDS
from features import dimension_display, number, point, selected, visible

DEFAULT_PLANE = Vec3(0, 0, 1)
ARROW = "_CLOSEDFILLED"


def ccw_angle(first, second):
    return math.degrees(math.atan2(first.cross(second).z,
                                   first.dot(second))) % 360


def radial_tip(feature, location, tol):
    """Check a WCS point against the radius and the bounded CCW arc interval."""
    center = feature.ocs().to_wcs(feature.dxf.center)
    radial = location - center
    radius = feature.dxf.radius
    if radius <= tol or radial.magnitude <= tol:
        return False
    if abs(radial.z) > tol or abs(radial.magnitude - radius) > tol:
        return False
    if feature.dxftype() == "CIRCLE":
        return True
    start = feature.dxf.start_angle
    span = arc_angle_span_deg(start, feature.dxf.end_angle)
    offset = (radial.angle_deg - start) % 360
    allowance = math.degrees(math.asin(min(1, tol / radius)))
    return span > 0 and (offset <= span + allowance
                         or 360 - offset <= allowance)


def dimension_entity(doc, handle, dimtype):
    entity = selected(doc, handle, "DIMENSION")
    if entity is None:
        return None, ("FAIL", {
            "reason": "Required native DIMENSION missing",
            "handle": handle
        })
    if entity.dimtype != dimtype:
        return None, ("FAIL", {
            "reason": "Wrong native DIMENSION subtype",
            "handle": handle,
            "expected_type": dimtype,
            "actual_type": entity.dimtype
        })
    if not visible(doc, entity):
        return None, ("FAIL", {
            "reason": "Required dimension is hidden",
            "handle": handle
        })
    if not Vec3(entity.dxf.get("extrusion",
                               DEFAULT_PLANE)).isclose(DEFAULT_PLANE):
        return None, ("NOT_TESTED", {
            "reason": "Requires an XY dimension",
            "handle": handle
        })
    return entity, None


def saved_arrows(graphics, count):
    """Identify cached arrow tips for the default closed filled arrow block."""
    inserts = [e for e in graphics if e.dxftype() == "INSERT"]
    if len(inserts) != count or any(e.dxf.name.upper() != ARROW
                                    for e in inserts):
        return None
    return [e.dxf.insert for e in inserts]


def radius_dimension(doc, rule, tol):
    dim, error = dimension_entity(doc, rule["handle"], 4)
    if error:
        return error
    handle = rule["feature_handle"]
    feature = selected(doc, handle, "ARC") or selected(doc, handle, "CIRCLE")
    if feature is None:
        return "FAIL", {
            "reason": "Required ARC or CIRCLE missing",
            "feature_handle": handle
        }
    if not feature.dxf.extrusion.isclose(DEFAULT_PLANE):
        return "NOT_TESTED", {
            "reason": "Requires an XY target curve",
            "feature_handle": handle
        }
    feature_visible = visible(doc, feature)
    expected_center = point(rule["center"])
    expected_radius = number(rule["radius"], "radius")
    if expected_radius <= tol:
        raise ValueError("Expected radius must exceed geometric tolerance")
    feature_center = feature.ocs().to_wcs(feature.dxf.center)
    dim_center = dim.dxf.get("defpoint")
    tip = dim.dxf.get("defpoint4")
    if dim_center is None or tip is None:
        return "FAIL", {
            "reason": "Missing radial definition points",
            "handle": rule["handle"]
        }
    on_curve = radial_tip(feature, tip, tol)
    evidence = dict(dimension_handle=dim.dxf.handle,
                    feature_handle=handle,
                    feature_center=list(feature_center),
                    measured_radius=feature.dxf.radius,
                    attachment_point=list(tip),
                    attachment_on_curve=on_curve,
                    feature_visible=feature_visible)
    geometry_ok = (feature_center.distance(expected_center) <= tol
                   and feature_center.distance(dim_center) <= tol
                   and abs(feature.dxf.radius - expected_radius) <= tol
                   and on_curve and feature_visible)
    graphics = list(dim.virtual_entities())
    display = {"prefix": "R", **rule.get("display", {})}
    status, detail = dimension_display(dim,
                                       expected_radius,
                                       tol,
                                       display,
                                       evidence,
                                       geometry_ok,
                                       graphics=graphics)
    if status == "FAIL":
        return status, detail
    arrows = saved_arrows(graphics, 1)
    if arrows is None:
        return "NOT_TESTED", {
            **detail, "reason":
            "Saved radial arrow geometry is unavailable or unsupported"
        }
    if any(not visible(doc, e, dim.dxf.layer) for e in graphics if e.dxftype() == "INSERT"):
        return "FAIL", {**detail, "reason": "Saved radial arrow is hidden"}
    actual_tip = arrows[0]
    detail["saved_arrow_tip"] = list(actual_tip)
    if actual_tip.distance(tip) > tol:
        return "FAIL", {
            **detail, "reason":
            "Saved arrow tip differs from the radial attachment point"
        }
    return status, detail


def on_ray(vec, reference, degrees, linear_tolerance):
    if vec.magnitude <= linear_tolerance:
        return False
    deviation = min(ccw_angle(vec, reference), ccw_angle(reference, vec))
    return deviation <= degrees and abs(vec.z) <= linear_tolerance


def angular_dimension(doc, rule, tol):
    dim, error = dimension_entity(doc, rule["handle"], 5)
    if error:
        return error
    vertex = point(rule["vertex"])
    rays = [point(p) - vertex for p in rule["ray_points"]]
    degrees = number(rule["degrees"], "angle")
    angular_tol = number(rule["tolerance_deg"], "angular tolerance")
    if (len(rays) != 2 or not 0 < degrees < 360 or not 0 < angular_tol < 90
            or any(r.magnitude <= tol or abs(r.z) > tol for r in rays)
            or abs(ccw_angle(*rays) - degrees) > angular_tol):
        raise ValueError(
            "Expected two ordered XY rays consistent with the contracted angle"
        )
    actual_vertex = dim.dxf.get("defpoint4")
    ends = [dim.dxf.get(k) for k in ("defpoint2", "defpoint3")]
    if actual_vertex is None or any(p is None for p in ends):
        return "FAIL", {
            "reason": "Missing angular definition points",
            "handle": rule["handle"]
        }
    actual_rays = [end - actual_vertex for end in ends]
    rays_match = all(
        on_ray(ray, ref, angular_tol, tol)
        for ray, ref in zip(actual_rays, rays))
    evidence = dict(dimension_handle=dim.dxf.handle,
                    vertex=list(actual_vertex),
                    ray_points=[list(p) for p in ends],
                    rays_match=rays_match)
    graphics = list(dim.virtual_entities())
    display = {"suffix": "°", **rule.get("display", {})}
    status, detail = dimension_display(dim,
                                       degrees,
                                       angular_tol,
                                       display,
                                       evidence,
                                       actual_vertex.distance(vertex) <= tol
                                       and rays_match,
                                       angular=True,
                                       graphics=graphics)
    if status == "FAIL":
        return status, detail
    arrows = saved_arrows(graphics, 2)
    if arrows is None:
        return "NOT_TESTED", {
            **detail, "reason":
            "Saved angular arrow geometry is unavailable or unsupported"
        }
    detail["saved_arrow_tips"] = [list(p) for p in arrows]
    matches = any(
        all(
            on_ray(p - vertex, ray, angular_tol, tol)
            for p, ray in zip(order, rays))
        for order in (arrows, arrows[::-1]))
    if not matches:
        return "FAIL", {
            **detail, "reason":
            "Saved angular arrow tips do not match the contracted rays"
        }
    sector_arcs = [
        arc for arc in graphics
        if arc.dxftype() == "ARC" and arc.dxf.center.distance(vertex) <= tol
    ]
    if not sector_arcs:
        return "NOT_TESTED", {
            **detail, "reason": "Saved angular dimension arc is unavailable"
        }
    start = rays[0].angle_deg
    spans = []
    inside = True
    for arc in sector_arcs:
        span = arc_angle_span_deg(arc.dxf.start_angle, arc.dxf.end_angle)
        spans.append(span)
        offset = (arc.dxf.start_angle - start) % 360
        if 360 - offset <= angular_tol:
            offset -= 360
        inside &= 0 < span and offset + span <= degrees + angular_tol
    detail["saved_arc_sweeps"] = spans
    if not inside or max(spans) > degrees + angular_tol:
        return "FAIL", {
            **detail, "reason":
            "Saved angle arc does not show the contracted sector"
        }
    radius = arrows[0].distance(vertex)
    if (abs(arrows[1].distance(vertex) - radius) > tol
            or any(abs(a.dxf.radius - radius) > tol for a in sector_arcs)):
        return "FAIL", {**detail, "reason": "Saved arc radius differs from arrow radius",
                        "arrow_radius": radius, "arc_radii": [a.dxf.radius for a in sector_arcs]}
    pieces = [e for e in graphics if e.dxftype() in ("INSERT", "ARC")]
    if any(not visible(doc, e, dim.dxf.layer) for e in pieces):
        return "FAIL", {**detail, "reason": "Saved angular arrow or arc is hidden"}
    if len(sector_arcs) != sum(e.dxftype() == "ARC" for e in graphics):
        return "FAIL", {**detail, "reason": "Saved arc has a different vertex"}
    if any(not a.dxf.extrusion.isclose(DEFAULT_PLANE) for a in sector_arcs):
        return "NOT_TESTED", {**detail, "reason": "Non-XY display arc"}
    intervals = []
    for arc, sweep in zip(sector_arcs, spans):
        lo = (arc.dxf.start_angle - start) % 360
        if 360 - lo <= angular_tol:
            lo -= 360
        intervals.append((lo, lo + sweep))
    intervals.sort()
    # A closed-filled arrow has unit length in its block. The saved insertion
    # scale gives its actual footprint, including renderer-specific overrides.
    inserts = [e for e in graphics if e.dxftype() == "INSERT"]
    for ray, margin in ((rays[0], intervals[0][0]), (rays[1], degrees-intervals[-1][1])):
        arrow = min(inserts, key=lambda e: (e.dxf.insert-vertex).normalize().distance(ray.normalize()))
        extent = abs(arrow.dxf.xscale)
        if math.radians(max(0, margin-angular_tol)) * radius > extent + tol:
            return "FAIL", {**detail, "reason": "Saved angle arc stops short of arrow"}
    labels = [e for e in graphics if e.dxftype() in ("TEXT", "MTEXT")]
    for (_, end), (begin, _) in zip(intervals, intervals[1:]):
        if begin < end-angular_tol:
            return "FAIL", {**detail, "reason": "Overlapping saved angle arcs"}
        if begin <= end+angular_tol:
            continue
        if len(labels) != 1:
            return "NOT_TESTED", {**detail, "reason": "Cannot locate text break"}
        box = bbox.extents(labels)
        if not box.has_data:
            return "NOT_TESTED", {**detail, "reason": "Cannot measure saved label bounds"}
        padding = abs(dim.override().get("dimgap", 0) * dim.override().get("dimscale", 1)) + tol
        box.grow(padding)
        # Include the cardinal extrema so the entire omitted arc is inside
        # the text envelope, also when the sector crosses zero degrees.
        angles = [start+end, start+begin]
        angles += [n*90 for n in range(math.ceil(angles[0]/90), math.floor(angles[1]/90)+1)]
        if any(not box.inside(vertex + Vec3.from_deg_angle(a, radius)) for a in angles):
            return "FAIL", {**detail, "reason": "Gap in saved angle arc outside the label"}
    return status, detail


def add_radial_dimension(layout,
                         feature,
                         attachment,
                         *,
                         tolerance,
                         dimstyle="Standard",
                         location=None,
                         **options):
    if (feature not in layout or feature.dxftype() not in ("ARC", "CIRCLE")
            or not feature.dxf.extrusion.isclose(DEFAULT_PLANE)):
        raise ValueError("Expected an XY CIRCLE or ARC in this layout")
    attach = point(tuple(attachment))
    if number(tolerance,
              "tolerance") <= 0 or not radial_tip(feature, attach, tolerance):
        raise ValueError("Radius attachment must lie on the target curve")
    if {"text", "radius", "angle", "mpoint"} & options.keys():
        raise ValueError(
            "Use automatic dimension text and the specified attachment")
    center = feature.ocs().to_wcs(feature.dxf.center)
    if location is not None:
        along = point(tuple(location)) - center
        if (along.magnitude <= tolerance or
            (center + along.normalize(feature.dxf.radius)).distance(attach)
                > tolerance):
            raise ValueError(
                "Text leader location must preserve the specified radial attachment"
            )
    kwargs = {} if location is None else {
        "location": location,
        "radius": feature.dxf.radius
    }
    dim = layout.add_radius_dim(center,
                                mpoint=attach,
                                dimstyle=dimstyle,
                                **kwargs,
                                **options)
    dim.render()
    return dim.dimension


def add_directed_angle(layout,
                       base,
                       vertex,
                       first,
                       second,
                       *,
                       dimstyle="Standard",
                       **options):
    center, a, b = (point(tuple(p)) for p in (vertex, first, second))
    u, v = a - center, b - center
    if (u.magnitude == 0 or v.magnitude == 0 or u.z or v.z
            or ccw_angle(u, v) == 0 or "text" in options):
        raise ValueError(
            "Expected two distinct ordered XY rays and automatic text")
    dim = layout.add_angular_dim_3p(base,
                                    center,
                                    a,
                                    b,
                                    dimstyle=dimstyle,
                                    **options)
    dim.render()
    return dim.dimension


RULES = {
    "radius-dimension": (radius_dimension, CHECK_FIELDS["radius-dimension"]),
    "angular-dimension": (angular_dimension, CHECK_FIELDS["angular-dimension"]),
}
