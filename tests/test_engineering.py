"""Regression probes of the engineering entry, source reconciliation and angle construction."""
import copy
import hashlib
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

import ezdxf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from deliver import compile_job, source_rows
from draw_from_order import generate
from prepare_order import prepare
from draft_angles import add_projected_angle
from engineering_features import angle_evidence, hole_group, hatch_polygon


class EngineeringTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.tempdir = Path(self.temp.name)
        self.example = ROOT / 'assets/engineering-example'
        load = lambda n: json.loads((self.example / n).read_text())
        self.order = load('order.json')
        self.baseline = load('baseline.json')
        self.binding = load('bindings.json')
        self.file = self.example / 'example.dxf'
        self.source = (self.example / 'order.json').read_bytes()
        self.tol = self.order['geometry_tolerance']
        self.holes, self.fill = self.baseline['job']['checks']

    def doc(self):
        return ezdxf.readfile(self.file)

    def cli(self, **overrides):
        output = self.tempdir / 'report.json'
        opts = {
            'source': self.example / 'order.json',
            'baseline': self.example / 'baseline.json',
            'baseline-sha256': (self.example / 'pin.txt').read_text().strip(),
            'document': self.example / 'design.txt',
            'bindings': self.example / 'bindings.json',
            'output': output
        }
        opts.update(overrides)
        args = []
        for k, v in opts.items():
            args += ['--' + k, str(v)]
        p = subprocess.run([
            sys.executable,
            str(ROOT / 'scripts/deliver.py'), *args,
            str(self.file)
        ],
                           capture_output=True,
                           text=True)
        return p.returncode, json.loads(output.read_text())

    def test_intact_order(self):
        rc, r = self.cli()
        self.assertEqual((rc, r['status'], r['engineering_release']),
                         (0, 'BASELINE_CHECKS_PASSED', False))

    def test_omitted_execution_assignment(self):
        self.binding['requirements'].pop()
        with self.assertRaisesRegex(ValueError, 'missing'):
            compile_job(self.baseline, source_rows(self.source, self.baseline),
                        self.binding)

    def test_omitted_baseline_requirement(self):
        self.baseline['job']['requirements'].pop()
        with self.assertRaisesRegex(ValueError, 'missing'):
            compile_job(self.baseline, source_rows(self.source, self.baseline),
                        self.binding)

    def test_baseline_value_conflicts_even_with_new_pin(self):
        self.holes['diameter'] *= 2
        b = self.tempdir / 'changed.json'
        b.write_text(json.dumps(self.baseline))
        rc, r = self.cli(
            baseline=b,
            **{'baseline-sha256': hashlib.sha256(b.read_bytes()).hexdigest()})
        self.assertEqual(rc, 2)
        self.assertIn('differs from source', r['reason'])

    def test_source_tolerance_changed_in_baseline(self):
        self.baseline['job']['tolerance'] *= 100
        with self.assertRaisesRegex(ValueError, 'tolerance'):
            source_rows(self.source, self.baseline)

    def test_assignment_cannot_change_rule(self):
        self.binding['degrees'] = 42
        with self.assertRaises(ValueError):
            compile_job(self.baseline, source_rows(self.source, self.baseline),
                        self.binding)

    def test_input_revision_mismatch(self):
        changed = self.tempdir / 'changed.json'
        changed.write_bytes(self.source + b' ')
        rc, r = self.cli(source=changed)
        self.assertEqual(rc, 2)
        self.assertIn('revision', r['reason'])

    def test_document_revision_mismatch(self):
        p = self.tempdir / 'change'
        p.write_text('superseded')
        rc, r = self.cli(document=p)
        self.assertEqual(rc, 2)
        self.assertIn('revision', r['reason'])

    def test_baseline_pin(self):
        rc, r = self.cli(**{'baseline-sha256': '0' * 64})
        self.assertEqual(rc, 2)
        self.assertIn('digest', r['reason'])

    def test_extra_hole(self):
        d = self.doc()
        d.modelspace().add_circle((66, 13),
                                  3.2,
                                  dxfattribs={'layer': self.holes['layer']})
        status, r = hole_group(d, self.holes, self.tol)
        self.assertEqual(status, 'FAIL')
        self.assertEqual(len(r['unexpected']), 1)

    def test_wrong_diameter_and_hidden(self):
        d = self.doc()
        c = d.modelspace().query('CIRCLE').first
        c.dxf.radius *= .9
        self.assertEqual(hole_group(d, self.holes, self.tol)[0], 'FAIL')
        c.dxf.radius /= .9
        c.dxf.invisible = 1
        self.assertEqual(hole_group(d, self.holes, self.tol)[0], 'FAIL')

    def test_hatch_order_and_equal_area_offset(self):
        d = self.doc()
        r = copy.deepcopy(self.fill)
        v = r['vertices']
        r['vertices'] = list(reversed(v[1:] + v[:1]))
        self.assertEqual(hatch_polygon(d, r, self.tol)[0], 'PASS')
        r['vertices'] = [[x + 1, y] for x, y in v]
        self.assertEqual(hatch_polygon(d, r, self.tol)[0], 'FAIL')

    def test_hatch_island_pending(self):
        d = self.doc()
        d.modelspace().query('HATCH').first.paths.add_polyline_path(
            [(71, 7), (72, 7), (71, 8)], is_closed=True)
        self.assertEqual(
            hatch_polygon(d, self.fill, self.tol)[0], 'NOT_TESTED')

    def test_drawing_does_not_overwrite(self):
        p = self.tempdir / 'existing.dxf'
        p.write_bytes(b'original')
        with self.assertRaises(FileExistsError):
            generate(self.example / 'order.json', p)
        self.assertEqual(p.read_bytes(), b'original')

    def test_drawing_unresolved_blocks(self):
        self.order['requirements'][0][
            'open_question'] = 'Confirm the hole type'
        p = self.tempdir / 'pending.json'
        p.write_text(json.dumps(self.order))
        out = self.tempdir / 'unissued.dxf'
        with self.assertRaises(ValueError):
            generate(p, out)
        self.assertFalse(out.exists())

    def test_parameterized_regeneration(self):
        rule = self.order['requirements'][0]['checks'][0]
        rule['diameter'] = 9.7
        rule['centers'] = [[5, 3], [17, 7]]
        p = self.tempdir / 'parameters.json'
        p.write_text(json.dumps(self.order))
        out = self.tempdir / 'part.dxf'
        generate(p, out)
        self.assertEqual(
            sorted((c.dxf.center.x, c.dxf.center.y, 2 * c.dxf.radius)
                   for c in ezdxf.readfile(out).modelspace().query('CIRCLE')),
            [(5, 3, 9.7), (17, 7, 9.7)])

    def test_acute_generator_in_each_quadrant(self):
        rand = random.Random(20261202)
        d = ezdxf.new('R2013', setup=True)
        m = d.modelspace()
        expected = []
        for xsign, ysign in [(1, 1), (1, -1), (-1, 1), (-1, -1)]:
            for _ in range(4):
                x = xsign * rand.uniform(2, 80)
                y = ysign * rand.uniform(2, 80)
                a = add_projected_angle(m, (0, 0), (x, y), (1, 1),
                                        override={
                                            'dimadec': 3,
                                            'dimdsep': 46
                                        })
                expected.append(
                    (a.dxf.handle, math.degrees(math.atan2(abs(y), abs(x)))))
        file = self.tempdir / 'quad.dxf'
        d.saveas(file)
        saved = ezdxf.readfile(file)
        for h, want in expected:
            e = saved.entitydb[h]
            labels = [
                v.plain_text() for v in e.virtual_entities()
                if v.dxftype() == 'MTEXT'
            ]
            self.assertAlmostEqual(float(labels[0].rstrip('°')),
                                   want,
                                   places=2)

    def test_native_angle_reflex_and_unrelated_at_same_angle(self):
        d = ezdxf.new('R2013', setup=True)
        m = d.modelspace()
        fr = m.add_line((0, 5), (12, 0))
        pl = m.add_line((0, -2), (12, -8))
        r = dict(front_handle=fr.dxf.handle,
                 plan_handle=pl.dxf.handle,
                 mode='front',
                 degrees=math.degrees(math.atan2(5, 12)),
                 tolerance_deg=.01)
        cases = [((0, 5), (12, 0), (4, 5), 'PASS'),
                 ((0, 5), (4, 5), (12, 0), 'FAIL'),
                 ((100, 105), (112, 100), (104, 105), 'FAIL')]
        for c, a, b, want in cases:
            dim = m.add_angular_dim_3p((c[0] + 4, c[1] - 1),
                                       c,
                                       a,
                                       b,
                                       dimstyle='Standard',
                                       override={
                                           'dimadec': 3,
                                           'dimdsep': 46
                                       })
            dim.render()
            r['dimension_handle'] = dim.dimension.dxf.handle
            self.assertEqual(angle_evidence(d, r, .00001)[0], want)
            m.delete_entity(dim.dimension)

    def test_unlisted_native_reflex_conflicts_with_correct_note(self):
        d = ezdxf.new('R2013', setup=True)
        m = d.modelspace()
        fr = m.add_line((0, 5), (12, 0))
        pl = m.add_line((0, -2), (12, -8))
        note = m.add_text('front = 22.62 deg')
        r = dict(front_handle=fr.dxf.handle,
                 plan_handle=pl.dxf.handle,
                 mode='front',
                 degrees=22.62,
                 tolerance_deg=.01,
                 text_handle=note.dxf.handle,
                 prefix='front = ',
                 suffix=' deg')
        self.assertEqual(angle_evidence(d, r, .00001)[0], 'PASS')
        dim = m.add_angular_dim_3p((3, 4), (0, 5), (4, 5), (12, 0),
                                   dimstyle='Standard',
                                   override={'dimadec': 3})
        dim.render()
        status, obs = angle_evidence(d, r, .00001)
        self.assertEqual(status, 'FAIL')
        self.assertAlmostEqual(
            obs['associated_native_dimensions'][0]['native_degrees'],
            337.38,
            places=2)

    def test_prepared_baseline_verifies_without_retyping(self):
        base, binding = prepare(self.example / 'order.json',
                                self.example / 'design.txt')
        f = self.tempdir / 'base.json'
        f.write_text(json.dumps(base))
        q = self.tempdir / 'bind.json'
        q.write_text(json.dumps(binding))
        rc, r = self.cli(
            baseline=f,
            bindings=q,
            **{'baseline-sha256': hashlib.sha256(f.read_bytes()).hexdigest()})
        self.assertEqual((rc, r['status']), (0, 'BASELINE_CHECKS_PASSED'))

    def test_template_leaves_symbolic_handles_unbound(self):
        self.order['requirements'][0]['checks'] = [{
            'id': 'linear',
            'kind': 'dimension',
            'handle': '@bar',
            'measurement': 12,
            'anchors': [[0, 0], [12, 0]]
        }]
        p = self.tempdir / 'with-slot.json'
        p.write_text(json.dumps(self.order))
        base, binding = prepare(p)
        self.assertEqual(binding['handles'], {'bar': None})
        with self.assertRaisesRegex(ValueError, 'handle mapping'):
            compile_job(base, source_rows(p.read_bytes(), base), binding)


if __name__ == '__main__':
    unittest.main(verbosity=2)
