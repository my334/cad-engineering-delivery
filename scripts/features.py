"""Measure explicitly contracted, model-space features in a saved DXF."""
import math
import re
from ezdxf.math import Matrix44, Vec3
from ezdxf.xclip import XClip
from geometry import segment_check

from service_job import number

def point(value):
    if not isinstance(value, (list, tuple)) or len(value) not in (2, 3):
        raise ValueError("point must have two or three coordinates")
    return Vec3([number(v, "coordinate") for v in value])


def selected(doc, handle, kind):
    if not isinstance(handle, str) or not handle:
        raise ValueError("missing entity handle")
    entity = doc.entitydb.get(handle.upper())
    if entity is None or not entity.is_alive or entity.dxftype(
    ) != kind or entity.dxf.owner != doc.modelspace().layout_key:
        return None
    return entity


def visible(doc, entity, inherited=None):
    name = entity.dxf.layer
    layer = doc.layers.get(inherited if name == "0" and inherited else name)
    return not (layer.is_off() or layer.is_frozen() or entity.dxf.get("invisible", 0))


def dimension(doc, rule, tol):
    entity = selected(doc, rule['handle'], 'DIMENSION')
    if entity is None:
        return 'FAIL', {
            'reason': 'Required native modelspace DIMENSION missing'
        }
    if not visible(doc, entity):
        return 'FAIL', {'reason': 'Required dimension is hidden', 'handle': rule['handle']}
    if entity.dimtype not in (0, 1):
        return 'NOT_TESTED', {
            'reason': 'Only linear/aligned dimensions are supported'
        }
    expected = number(rule['measurement'], 'measurement')
    anchors = [point(v) for v in rule['anchors']]
    if expected < 0 or len(anchors) != 2:
        raise ValueError(
            "Expected nonnegative measurement and two definition points")
    a, b = entity.dxf.defpoint2, entity.dxf.defpoint3
    error = min(
        max(a.distance(p), b.distance(q)) for p, q in (anchors, anchors[::-1]))
    return dimension_display(entity, expected, tol, rule.get('display', {}),
                             {'anchor_error': error}, error <= tol)


def dimension_display(entity,
                      expected,
                      tol,
                      display,
                      evidence,
                      geometry_ok,
                      *,
                      angular=False,
                      graphics=None):
    """Reconcile saved text, measurement, linear scale and already-checked geometry."""
    if not isinstance(display, dict) or set(display) - {
            'scale', 'tolerance', 'decimal', 'decimals', 'prefix', 'suffix'
    }:
        raise ValueError("invalid display specification")
    scale = number(display.get('scale', 1), 'display scale')
    dt = number(display.get('tolerance', tol * scale), 'display tolerance')
    decimal = display.get('decimal', '.')
    prefix = display.get('prefix', '')
    suffix = display.get('suffix', '')
    if scale <= 0 or dt < 0 or decimal not in ('.', ',') or not all(
            isinstance(s, str) for s in (prefix, suffix)):
        raise ValueError("invalid display scale, tolerance or text format")
    decimals = display.get('decimals')
    if 'decimals' in display and (type(decimals) is not int
                                  or not 0 <= decimals <= 16):
        raise ValueError("decimals must be an integer from 0 to 16")
    if angular and scale != 1:
        raise ValueError("An angular display must use scale 1")
    measured = entity.get_measurement()
    factor = 1 if angular else entity.override().get('dimlfac', 1.)
    detail = dict(evidence,
                  measurement=measured,
                  expected=expected,
                  text_override=entity.dxf.get('text', ''),
                  expected_display=expected * scale,
                  effective_scale=factor,
                  expected_scale=scale,
                  display_tolerance=dt)
    if graphics is None:
        graphics = entity.virtual_entities()
    labels = [e for e in graphics if e.dxftype() in ("TEXT", "MTEXT")]
    texts = [e.plain_text() for e in labels]
    if any(not visible(entity.doc, label, entity.dxf.layer) for label in labels):
        return "FAIL", {**detail, "stored_text": texts, "reason": "Saved dimension label is hidden"}
    detail['stored_text'] = texts
    if not geometry_ok or abs(
            measured -
            expected) > tol or detail['text_override'] not in ('', '<>'):
        return 'FAIL', detail
    if factor < 0:
        return 'NOT_TESTED', {
            **detail, 'reason':
            'Negative DIMLFAC has layout-specific semantics'
        }
    if not math.isclose(factor, scale, rel_tol=1e-10, abs_tol=0):
        return 'FAIL', {
            **detail, 'reason':
            'Display scale differs from the contracted conversion'
        }
    if len(texts) != 1:
        return 'NOT_TESTED', {
            **detail, 'reason': 'Expected one saved primary dimension label'
        }
    label = texts[0].strip()
    if not (label.startswith(prefix) and label.endswith(suffix)):
        return 'FAIL', {
            **detail, 'reason': 'Required prefix or suffix missing'
        }
    end = len(label) - len(suffix)
    token = label[len(prefix):end]
    sep = re.escape(decimal)
    if not re.fullmatch(
            r'[+-]?(?:[0-9]+(?:' + sep + r'[0-9]*)?|' + sep + r'[0-9]+)',
            token):
        return 'NOT_TESTED', {
            **detail, 'reason':
            'Non-decimal, stacked or unsupported dimension text'
        }
    observed_decimals = len(token.partition(decimal)[2])
    if decimals is not None and observed_decimals != decimals:
        return 'FAIL', {
            **detail, 'displayed_decimals': observed_decimals,
            'expected_decimals': decimals
        }
    value = float(token.replace(decimal, '.'))
    detail['displayed'] = value
    return ('PASS' if abs(value - expected * scale) <= dt +
            math.ulp(expected * scale) else 'FAIL'), detail


def shared_span(doc, rule, tol):
    """Distance between two parallel, overlapping LINEs in each drawing view."""
    target = number(rule['measurement'], 'measurement')
    views = rule['views']
    if target <= 0 or not isinstance(views, list) or len(views) < 2:
        raise ValueError(
            "A positive target and at least two views are required")
    readings = []
    names = set()
    used = set()
    for v in views:
        if set(v) != {"name", "handles"}:
            raise ValueError("Unknown or missing view fields")
        name = v['name']
        handles = v['handles']
        if not isinstance(
                name,
                str) or not name.strip() or name in names or not isinstance(
                    handles, list) or len(handles) != 2:
            raise ValueError(
                "Each view requires a unique name and two LINE handles")
        names.add(name)
        pair = [selected(doc, h, 'LINE') for h in handles]
        ids = {h.upper() for h in handles}
        if len(ids) != 2 or ids & used:
            raise ValueError("Each view requires distinct entities")
        used.update(ids)
        if any(e is None for e in pair):
            return 'FAIL', {
                'view': name,
                'reason': 'Missing boundary LINE',
                'handles': handles
            }
        (p, q), (a, b) = [(e.dxf.start, e.dxf.end) for e in pair]
        if min(p.distance(q), a.distance(b)) <= tol:
            return 'FAIL', {'view': name, 'reason': 'Degenerate edge'}
        if max(v.z for v in (a, b, p, q)) - min(v.z
                                                for v in (a, b, p, q)) > tol:
            return 'NOT_TESTED', {
                'view': name,
                'reason': 'Requires a common XY view plane'
            }
        if not all(visible(doc, edge) for edge in pair):
            return "FAIL", {"view": name, "reason": "Hidden boundary LINE"}
        u = (q - p).normalize()
        ta, tb = (a - p).dot(u), (b - p).dot(u)
        lo, hi = max(0., min(ta, tb)), min(p.distance(q), max(ta, tb))
        if hi - lo <= tol:
            return "FAIL", {"view": name, "reason": "No common measurement interval"}
        normal = Vec3(-u.y, u.x, 0).normalize()
        ha, hb = (a-p).dot(normal), (b-p).dot(normal)
        heights = [ha + (hb-ha) * ((t-ta)/(tb-ta)) for t in (lo, hi)]
        widths = [abs(h) for h in heights]
        parallel_error = (b-a).cross(u).magnitude
        ok = (heights[0] * heights[1] > 0 and parallel_error <= tol
              and all(abs(w-target) <= tol + 4*math.ulp(target) for w in widths))
        readings.append(dict(view=name, handles=handles,
                             width=sum(widths)/2, endpoint_widths=widths,
                             parallel_error=parallel_error, projected_overlap=hi-lo,
                             within_tolerance=ok))
    all_widths = [w for r in readings for w in r["endpoint_widths"]]
    spread = max(all_widths) - min(all_widths)
    return ('PASS' if all(x['within_tolerance'] for x in readings)
            and spread <= tol + 4*math.ulp(target) else 'FAIL'), dict(expected=target,
                                                 view_spread=spread,
                                                 views=readings)


def visible_view_lines(doc, names):
    """Read straight edges in WCS and retain uncertainty about unsupported placements."""
    lines, unknown = [], set()

    def walk(entities, inherited, transform, ancestors):
        for e in entities:
            layer = e.dxf.layer.casefold()
            if layer == "0":
                layer = inherited
            if not visible(doc, e, inherited):
                continue
            kind = e.dxftype()
            if kind == "INSERT":
                name = e.dxf.name.casefold()
                block = doc.blocks.get(name)
                if (block is None or block.block.is_xref or block.block.is_xref_overlay
                        or name in ancestors or name.startswith("*u")
                        or (e.has_extension_dict and XClip(e).has_clipping_path and XClip(e).is_clipping_enabled)):
                    unknown.add(name)
                    continue
                if ((e.dxf.row_count > 1 and not e.dxf.row_spacing)
                        or (e.dxf.column_count > 1 and not e.dxf.column_spacing)):
                    unknown.add(name)
                    continue
                placements = e.multi_insert() if e.mcount > 1 else (e,)
                for ref in placements:
                    walk(block, layer, ref.matrix44() @ transform, ancestors | {name})
            elif layer in names:
                if kind in ("LINE", "LWPOLYLINE"):
                    segments = (e,) if kind == "LINE" else e.virtual_entities()
                    for edge in segments:
                        if edge.dxftype() == "LINE":
                            if ancestors:
                                placed = edge.copy()
                                placed.transform(transform)
                                placed.dxf.handle = e.dxf.handle
                                lines.append(placed)
                            else:
                                lines.append(edge)
                elif kind in ("POLYLINE", "SPLINE", "XLINE", "RAY", "ACAD_PROXY_ENTITY"):
                    unknown.add(kind)

    walk(doc.modelspace(), "0", Matrix44(), set())
    return lines, sorted(unknown)


def view_edge(doc, rule, tol):
    """Positive required native straight-edge coverage in a registered model-space XY view."""
    origin = point(rule['origin'])
    axis = point(rule['x_axis'])
    if abs(axis.z) > 1e-9 or abs(axis.magnitude - 1) > 1e-9:
        raise ValueError("x_axis must be a unit vector in the XY plane")
    handedness = rule.get('handedness', 1)
    if type(handedness) is not int or handedness not in (-1, 1):
        raise ValueError("handedness must be +1 or -1")
    perpendicular = Vec3(-axis.y, axis.x, 0) * handedness

    def transform(coords):
        if len(coords) != 2:
            raise ValueError("Expected two view-local coordinates")
        v = point(coords)
        return origin + axis * v.x + perpendicular * v.y

    a, b = transform(rule['a']), transform(rule['b'])
    if a.distance(b) <= 2 * tol: raise ValueError("Degenerate view edge")
    layers = rule['layers']
    if not isinstance(layers, list) or not layers or not all(
            isinstance(s, str) and s.strip() for s in layers):
        raise ValueError("At least one named drawing layer is required")
    presence = rule.get('presence', 'required')
    if presence not in ('required', 'absent'):
        raise ValueError("presence must be required or absent")
    names = {s.casefold() for s in layers}
    missing = names - {layer.dxf.name.casefold() for layer in doc.layers}
    if missing: return 'FAIL', {'missing_layers': sorted(missing)}
    lines, unsupported = visible_view_lines(doc, names)
    detail = segment_check(lines, a, b, tol, 'continuous')
    if presence == 'absent':
        if detail['pieces']:
            return 'FAIL', {
                **detail, 'reason':
                'Unexpected collinear material on excluded interval'
            }
        if unsupported:
            return 'NOT_TESTED', {'unsupported_on_layers': sorted(unsupported)}
        return 'PASS', {'pieces': 0, 'expected': 'absent'}
    if unsupported:
        return 'NOT_TESTED', {
            **detail, 'unsupported_on_layers': sorted(unsupported)
        }
    return ('PASS' if detail['pass'] else 'FAIL'), detail
