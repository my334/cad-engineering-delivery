"""Validate declared local DXF features using independently measured entities.
CLI: python verify_geometry.py drawing.dxf job.json. Modelspace only; unsupported entities are NOT_TESTED, not passed.
"""
import argparse, json, math, hashlib, sys
from pathlib import Path
import ezdxf
from geometry import segment_check, circle_tangent_to_segment
from features import dimension, shared_span, view_edge
from engineering_features import RULES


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
    checks = []
    m = doc.modelspace()
    for c in job['checks']:
        try:
            kind = c['kind']
            if kind in ('continuous', 'single', 'opening'):
                es = [
                    e for e in m
                    if e.dxf.layer.casefold() == c['layer'].casefold()
                ]
                if not es or any(e.dxftype() != 'LINE' for e in es):
                    checks.append(
                        dict(id=c['id'],
                             status='NOT_TESTED',
                             reason='Requires a dedicated native LINE layer'))
                    continue
                detail = segment_check(es, c['a'], c['b'], t, kind)
            elif kind in RULES:
                status, detail = RULES[kind][0](doc, c, t)
                checks.append(dict(id=c['id'], status=status, detail=detail))
                continue
            elif kind in ('dimension', 'shared_span', 'view_edge'):
                handler = {
                    'dimension': dimension,
                    'shared_span': shared_span,
                    'view_edge': view_edge
                }[kind]
                status, detail = handler(doc, c, t)
                checks.append(dict(id=c['id'], status=status, detail=detail))
                continue
            elif kind == 'tangent':
                a, l = [
                    doc.entitydb.get(c[k])
                    for k in ('arc_handle', 'line_handle')
                ]
                if a is None or l is None or a.dxftype() != 'ARC' or l.dxftype(
                ) != 'LINE' or a not in m or l not in m:
                    checks.append(
                        dict(id=c['id'],
                             status='NOT_TESTED',
                             reason='Expected modelspace ARC/LINE'))
                    continue
                detail = circle_tangent_to_segment(a, l, c['endpoint'], t,
                                                   c['angular_tolerance_deg'])
            else:
                checks.append(
                    dict(id=c['id'],
                         status='NOT_TESTED',
                         reason='Unsupported check'))
                continue
            checks.append(
                dict(id=c['id'],
                     status='PASS' if detail['pass'] else 'FAIL',
                     detail=detail))
        except Exception as exc:
            checks.append(
                dict(id=c.get('id', 'unknown'),
                     status='NOT_TESTED',
                     reason=str(exc)))
    status = 'FAIL' if any(
        x['status'] == 'FAIL'
        for x in checks) else ('NOT_TESTED' if not checks or any(
            x['status'] != 'PASS' for x in checks) else 'PARTIAL_PASS')
    return dict(status=status,
                checks=checks,
                scope='declared local geometry only')


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('dxf', type=Path)
    a.add_argument('job', type=Path)
    args = a.parse_args()
    try:
        r = check(ezdxf.readfile(args.dxf), json.loads(args.job.read_text()))
        r['sha256'] = hashlib.sha256(args.dxf.read_bytes()).hexdigest()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if r['status'] == 'PARTIAL_PASS' else 1)
    except Exception as exc:
        print(json.dumps(dict(status='BLOCKED', reason=str(exc))))
        sys.exit(2)
