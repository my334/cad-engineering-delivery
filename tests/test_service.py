"""End-to-end service regressions. Run with python tests/test_service.py [results.json]."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import ezdxf
from ezdxf.math import Vec3

ROOT = Path(__file__).resolve().parents[1]
ROWS = []


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')
    return path


def check(label, expected, actual):
    ROWS.append({
        'case': label,
        'expected': expected,
        'actual': actual,
        'matched': actual == expected
    })


def make_job(rules):
    return dict(tolerance=1e-6,
                checks=rules,
                requirements=[{
                    'id': 'design-' + r['id'],
                    'source': 'independent test specification',
                    'checks': [r['id']]
                } for r in rules])


def call(config, doc, out, job=None, timeout=None):
    args = [
        sys.executable,
        str(ROOT / 'scripts/run.py'), '--config',
        str(config), '--output',
        str(out)
    ]
    if job is not None: args += ['--job', str(job)]
    if timeout is not None: args += ['--timeout', str(timeout)]
    return subprocess.run(args + [str(doc)],
                          capture_output=True,
                          text=True,
                          timeout=30,
                          env={
                              **os.environ, 'PYTHONDONTWRITEBYTECODE': '1'
                          })


def run():
    with tempfile.TemporaryDirectory() as tmp:
        wd = Path(tmp)
        cfg = dump(wd / 'config.json', {
            'geometry_tolerance': 1e-6,
            'insunits': 4,
            'required_layers': ['E']
        })

        def evaluate(label, expected, d, job=None):
            src = wd / (label + '.dxf')
            d.saveas(src)
            out = wd / (label + '.report.json')
            spec = dump(wd / (label + '.job.json'),
                        job) if job is not None else None
            before = hashlib.sha256(src.read_bytes()).hexdigest()
            p = call(cfg, src, out, spec)
            j = json.loads(out.read_text())
            exits = {
                'FAILED': 1,
                'PARTIAL_PASS': 0,
                'PASS_DECLARED_SCOPE': 0,
                'REVIEW_REQUIRED': 3,
                'BLOCKED': 2
            }
            assert p.returncode == exits[j['status']]
            assert hashlib.sha256(src.read_bytes()).hexdigest() == before
            if j['results']: assert j['results'][0]['sha256'] == before
            check(label, expected, j['status'])
            return src, spec, out

        def drawing():
            d = ezdxf.new('R2010', setup=True)
            d.units = 4
            d.layers.new('E')
            d.modelspace().add_line((0, 0), (10, 0), dxfattribs={'layer': 'E'})
            return d

        def dim_case(label,
                     measurement,
                     style_scale,
                     display,
                     expected,
                     changed_text=None,
                     rewrite_factor=None,
                     custom_text=None):
            d = drawing()
            m = d.modelspace()
            obj = m.add_linear_dim(
                base=(0, 8),
                p1=(0, 0),
                p2=(measurement, 0),
                dimstyle='Standard',
                override={
                    'dimlfac': style_scale,
                    'dimdec': 3,
                    'dimzin': 8,
                    'dimdsep':
                    ord(display.get('decimal', '.')) if display else 46
                })
            obj.render()
            e = obj.dimension
            if changed_text is not None:
                block = d.blocks.get(e.dxf.geometry)
                t = next(t for t in block if t.dxftype() in ('TEXT', 'MTEXT'))
                if t.dxftype() == 'TEXT': t.dxf.text = changed_text
                else: t.text = changed_text
            if rewrite_factor is not None:
                o = e.override()
                o['dimlfac'] = rewrite_factor
                o.commit()
            if custom_text is not None: e.dxf.text = custom_text
            r = {
                'id': 'measured',
                'kind': 'dimension',
                'handle': e.dxf.handle,
                'measurement': measurement,
                'anchors': [[0, 0], [measurement, 0]]
            }
            if display is not None: r['display'] = display
            return evaluate(label, expected, d, make_job([r]))

        for width in (37.5, 68.25):
            dim_case('plain-' + str(width), width, 1, None,
                     'PASS_DECLARED_SCOPE')
            dim_case('wrong-scale-' + str(width), width, 2, None, 'FAILED')
        src, job, out = dim_case('converted', 1275, 0.001, {
            'scale': 0.001,
            'tolerance': .0005
        }, 'PASS_DECLARED_SCOPE')
        dim_case('rounding', 1265.47, .001, {
            'scale': .001,
            'tolerance': .0005
        }, 'PASS_DECLARED_SCOPE')
        dim_case('comma', 1250, .001, {
            'scale': .001,
            'decimal': ','
        }, 'PASS_DECLARED_SCOPE')
        dim_case('stored-glyph',
                 43.125,
                 1,
                 None,
                 'FAILED',
                 changed_text='86.25')
        dim_case('style-changed-after-render',
                 13,
                 1,
                 None,
                 'FAILED',
                 rewrite_factor=2)
        dim_case('numeric-override', 18, 1, None, 'FAILED', custom_text='18')
        dim_case('exact-three-places', 1275, .001, {
            'scale': .001,
            'decimals': 3
        }, 'PASS_DECLARED_SCOPE')
        dim_case('wrong-four-places',
                 1275,
                 .001, {
                     'scale': .001,
                     'decimals': 3
                 },
                 'FAILED',
                 changed_text='1.2750')
        dim_case('required-trailing-zero',
                 1250,
                 .001, {
                     'scale': .001,
                     'decimals': 3
                 },
                 'FAILED',
                 changed_text='1.25')
        dim_case('unknown-format',
                 42,
                 1,
                 None,
                 'REVIEW_REQUIRED',
                 changed_text='42 ±0.1')

        def spans(label, left, right, target, expected, skew=0, rotated=False):
            d = drawing()
            m = d.modelspace()
            views = []
            for i, (name, width) in enumerate([('front', left),
                                               ('top', right)]):
                u = Vec3(.6, .8, 0) if i and rotated else Vec3(1, 0, 0)
                v = Vec3(-u.y, u.x, 0)
                o = Vec3(40 * i, 60 * i, 0)
                a = m.add_line(o, o + 20 * u)
                b = m.add_line(o + width * v + 20 * u,
                               o + (width + (skew if i else 0)) * v)
                views.append({
                    'name': name,
                    'handles': [a.dxf.handle, b.dxf.handle]
                })
            evaluate(
                label, expected, d,
                make_job([
                    dict(id='rib',
                         kind='shared_span',
                         measurement=target,
                         views=views)
                ]))

        spans('rib-10-20', 10, 20, 10, 'FAILED')
        spans('rib-10-10', 10, 10, 10, 'PASS_DECLARED_SCOPE')
        spans('two-consistent-but-wrong', 20, 20, 10, 'FAILED')
        spans('rotated-13.25',
              13.25,
              13.25,
              13.25,
              'PASS_DECLARED_SCOPE',
              rotated=True)
        spans('nonparallel', 10, 10, 10, 'FAILED', skew=.1)

        def edge_case(label,
                      flat,
                      slope,
                      expected,
                      open_question=False,
                      unsupported=False):
            d = drawing()
            m = d.modelspace()
            layer = 'E'
            if flat:
                m.add_lwpolyline([(50, 41), (56, 41), (68, 41)],
                                 dxfattribs={'layer': layer})
            if slope:
                m.add_line((50, 47), (68, 41), dxfattribs={'layer': layer})
            if unsupported:
                b = d.blocks.new('B')
                b.add_line((0, 0), (5, 0))
                m.add_blockref('B', (60, 41), dxfattribs={'layer': layer})
            z = dict(kind='view_edge',
                     layers=[layer],
                     origin=[47, 35],
                     x_axis=[1, 0],
                     b=[21, 6])
            rules = [
                dict(**z, id='platform', a=[3, 6]),
                dict(**z, id='obsolete-slope', a=[3, 12], presence='absent')
            ]
            req = make_job(rules)
            if open_question:
                req = {
                    'tolerance':
                    1e-6,
                    'checks': [],
                    'requirements': [{
                        'id': 'edge',
                        'source': 'two source views',
                        'open_question': 'Which profile governs?'
                    }]
                }
            evaluate(label, expected, d, req)

        edge_case('edge-confirmed', True, False, 'PASS_DECLARED_SCOPE')
        edge_case('edge-wrong', False, True, 'FAILED')
        edge_case('obsolete-edge-left-behind', True, True, 'FAILED')
        edge_case('source-open',
                  False,
                  True,
                  'REVIEW_REQUIRED',
                  open_question=True)
        edge_case('unsupported-block-exclusion',
                  True,
                  False,
                  'REVIEW_REQUIRED',
                  unsupported=True)
        req = json.loads(job.read_text())
        r = req['checks'][0]
        evaluate(
            'unassigned', 'BLOCKED', drawing(), {
                **req, 'requirements': [{
                    'id': 'x',
                    'source': 'job',
                    'open_question': 'Missing selection'
                }]
            })
        evaluate('unknown-rule', 'REVIEW_REQUIRED', drawing(),
                 make_job([{
                     'id': 'unknown',
                     'kind': 'desktop-association'
                 }]))
        evaluate('misspelled-option', 'BLOCKED', drawing(),
                 make_job([{
                     **r, 'dispaly': {
                         'scale': 9
                     }
                 }]))
        evaluate('structure-only', 'PARTIAL_PASS', drawing())
        base = json.loads(cfg.read_text())
        bad = dump(wd / 'invalid.json', {
            **base, 'edittable_layers': ['E']
        })
        invalidout = wd / 'invalid-report.json'
        p = call(bad, src, invalidout)
        check('invalid-structural-field', 2, p.returncode)
        p = call(cfg, src, wd / 'missing-file.json', wd / 'absent.json')
        check('missing-job', 2, p.returncode)
        check(
            'timeout', 2,
            call(cfg, src, wd / 'timeout.json', job,
                 timeout=.000001).returncode)
        content = src.read_bytes()
        check(
            'input-path-protected', (2, True),
            (call(cfg, src, src, job).returncode, src.read_bytes() == content))
        old = out.read_bytes()
        check('report-preserved-on-retry', (2, True),
              (call(cfg, src, out, job).returncode, out.read_bytes() == old))
        target = wd / 'concurrent.json'
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            ps = list(ex.map(lambda _: call(cfg, src, target, job), range(2)))
        check('single-report-two-publishers', ([0, 2], 'PASS_DECLARED_SCOPE'),
              (sorted(p.returncode
                      for p in ps), json.loads(target.read_text())['status']))
    return ROWS


if __name__ == '__main__':
    rows = run()
    if len(sys.argv) > 1: dump(Path(sys.argv[1]), rows)
    print(
        json.dumps(
            {
                'matched': sum(r['matched'] for r in rows),
                'total': len(rows),
                'mismatches': [r for r in rows if not r['matched']]
            },
            ensure_ascii=False))
    sys.exit(not all(r['matched'] for r in rows))
