"""Validate declared local DXF features using independently measured entities.
CLI: python verify_geometry.py drawing.dxf job.json. Modelspace only; unsupported entities are NOT_TESTED, not passed.
"""
import argparse, json, math, sys
from tempfile import TemporaryDirectory
from collections import defaultdict
from pathlib import Path
import ezdxf
from geometry import segment_check, circle_tangent_to_segment
from features import dimension, shared_span, view_edge, selected, visible, point
from run import read_config, snapshot
from block_circles import placed_circles
from engineering_features import RULES
from curved_profiles import CURVES, feature_frame
from layer_geometry import inserted_layers


def check(doc, job):
    t = job['tolerance']
    if type(t) not in (float, int) or not math.isfinite(t) or t <= 0:
        raise ValueError('invalid tolerance')
    if not isinstance(job['checks'], list) or not job['checks']:
        raise ValueError('empty check list')
    ids = [c['id'] for c in job['checks']]
    if any(not isinstance(i, str) or not i
           for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('invalid or duplicate check ID')
    line_modes = ('continuous', 'single', 'opening')
    hole_modes = ('circle-pattern', 'bolt-circle', 'hole-grid')
    group_modes = hole_modes + ('circular-arc', 'line-set', 'path-outline', 'cut-clearance', 'feature-size', 'rounded-rectangle', 'straight-slot', 'hatch-boundary', 'polyline-outline', 'linear-size', 'diameter-size')
    kinds = {c['kind'] for c in job['checks'] if isinstance(c.get('kind'), str)}
    by_layer = defaultdict(list)
    inserts = []
    if kinds.intersection(line_modes + group_modes):
        for entity in doc.modelspace():
            by_layer[entity.dxf.layer.casefold()].append(entity)
            if entity.dxftype() == 'INSERT':
                inserts.append(entity)
    indirect = inserted_layers(doc, inserts) if kinds.intersection(set(group_modes + line_modes) - set(hole_modes)) else {}
    targets = {c["layer"].casefold() for c in job["checks"] if c.get("kind") in hole_modes
               and isinstance(c.get("layer"), str)}
    placed = placed_circles(doc, inserts, targets, t) if inserts and targets else ({},{})
    profiles = {c["layer"].casefold():c for c in job["checks"] if c.get("kind") in CURVES
                and isinstance(c.get("layer"), str)}
    handlers = {kind: pair[0] for kind, pair in RULES.items()}
    handlers.update(dimension=dimension, shared_span=shared_span, view_edge=view_edge)

    def measure(c):
        kind = c['kind']
        if kind in handlers:
            options = {'by_layer': by_layer, 'indirect': indirect} if kind in group_modes else {}
            if kind == "feature-size":
                options["frame"] = feature_frame(c, profiles, t)
            if kind in hole_modes:
                options["placed"] = placed
            status, detail = handlers[kind](doc, c, t, **options)
            return dict(status=status, detail=detail)
        if kind in line_modes:
            entities = by_layer.get(c['layer'].casefold(), ())
            if not entities or any(e.dxftype() != 'LINE' for e in entities):
                return dict(status='NOT_TESTED', reason='Requires a dedicated native LINE layer')
            layer = c['layer'].casefold()
            if indirect.get(layer) or indirect.get(None):
                return dict(status='NOT_TESTED', reason='Dedicated LINE layer has unmeasured block geometry')
            if any(not visible(doc, e) for e in entities):
                return dict(status='FAIL', reason='Hidden geometry on dedicated LINE layer')
            detail = segment_check(entities, point(c['a']), point(c['b']), t, kind)
        elif kind == 'tangent':
            arc = selected(doc, c['arc_handle'], 'ARC')
            line = selected(doc, c['line_handle'], 'LINE')
            if arc is None or line is None:
                return dict(status='NOT_TESTED', reason='Expected modelspace ARC/LINE')
            if not visible(doc, arc) or not visible(doc, line):
                return dict(status='FAIL', reason='Hidden tangent feature')
            detail = circle_tangent_to_segment(arc, line, point(c['endpoint']), t, c['angular_tolerance_deg'])
        else:
            return dict(status='NOT_TESTED', reason='Unsupported check')
        return dict(status='PASS' if detail['pass'] else 'FAIL', detail=detail)

    checks = []
    for c in job['checks']:
        try:
            result = measure(c)
        except Exception as exc:
            result = dict(status='NOT_TESTED', reason=str(exc))
        checks.append(dict(id=c['id'], **result))
    states = {row['status'] for row in checks}
    status = 'FAIL' if 'FAIL' in states else 'PARTIAL_PASS' if states == {'PASS'} else 'NOT_TESTED'
    return dict(status=status,
                checks=checks,
                scope='declared local geometry only')


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('dxf', type=Path)
    a.add_argument('job', type=Path)
    args = a.parse_args()
    try:
        job, _ = read_config(args.job)
        with TemporaryDirectory(prefix='local-dxf-') as tmp:
            saved = Path(tmp) / 'snapshot.dxf'
            sha = snapshot(args.dxf, saved)
            r = check(ezdxf.readfile(saved), job)
        r['sha256'] = sha
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if r['status'] == 'PARTIAL_PASS' else 1)
    except Exception as exc:
        print(json.dumps(dict(status='BLOCKED', reason=str(exc))))
        sys.exit(2)
