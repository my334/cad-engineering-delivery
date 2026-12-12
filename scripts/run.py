"""Verify structural rules and, optionally, every requirement in a declared DXF job."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

VERSION = '3.8.0'
STRUCTURE_FIELDS = {
    'geometry_tolerance', 'insunits', 'required_layers', 'editable_layers',
    'layer_rules', 'bylayer_layers', 'modelspace_inventory', 'plottable_layers'
}


def decode_json(raw):

    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result: raise ValueError('Duplicate JSON key: ' + k)
            result[k] = v
        return result

    def finite(token):
        raise ValueError('Non-finite JSON number: ' + token)

    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            finite(token)
        if value == 0 and any(c in '123456789' for c in token.lower().split('e')[0]):
            raise ValueError('JSON number underflows to zero: ' + token)
        return value

    return json.loads(raw, object_pairs_hook=unique, parse_constant=finite,
                      parse_float=finite_float)


def read_config(path):
    raw = path.read_bytes()
    return decode_json(raw), hashlib.sha256(raw).hexdigest()


def fresh_output(output, inputs):
    return (not output.exists() and not output.is_symlink()
            and all(output.resolve() != path.resolve() for path in inputs))


def status(structure, requirements, has_job):
    values = [item['status'] for item in structure + requirements]
    if 'FAIL' in values: return 'FAILED'
    if any(v != 'PASS' for v in values): return 'REVIEW_REQUIRED'
    return 'PASS_DECLARED_SCOPE' if has_job else 'PARTIAL_PASS'


def worker(path, cfg, job=None):
    import ezdxf
    from verify import verify
    from service_job import assess
    if not isinstance(cfg, dict) or set(cfg) - STRUCTURE_FIELDS:
        raise ValueError("Unknown structural configuration field")
    doc = ezdxf.readfile(path)
    local = assess(doc, job) if job is not None else {
        'local_checks': [],
        'requirements': []
    }
    # Structural audit can repair this in-memory object; run it after all feature readings.
    structure = verify(doc, cfg)
    if job is not None:
        structure['structural_scope_exclusions'] = structure.pop(
            'not_tested', [])
    return dict(**structure,
                **local,
                backend={'ezdxf': ezdxf.__version__},
                status=status(structure['checks'], local['requirements'], job
                              is not None))


def snapshot(src, dst):
    digest = hashlib.sha256()
    with src.open('rb') as inp, dst.open('xb') as out:
        before = os.fstat(inp.fileno())
        while chunk := inp.read(1024 * 1024):
            digest.update(chunk)
            out.write(chunk)
        after = os.fstat(inp.fileno())
    current = src.stat()

    def identity(s):
        return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)

    if identity(before) != identity(after) or identity(after) != identity(
            current):
        raise ValueError("Drawing changed during intake")
    return digest.hexdigest()


def publish(path, data):
    # Hard-link promotion cannot replace an existing report, including two concurrent publishers.
    fd, tmp = tempfile.mkstemp(prefix='.cad-report-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data,
                      stream,
                      ensure_ascii=False,
                      indent=2,
                      allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def verify_file(path, cfg, job, timeout):
    with tempfile.TemporaryDirectory(prefix='cad-readback-') as td:
        cached = Path(td) / 'snapshot.dxf'
        sha = snapshot(path, cached)
        try:
            p = subprocess.run([
                sys.executable,
                str(Path(__file__).resolve()), '--worker',
                str(cached)
            ],
                               input=json.dumps([cfg, job], allow_nan=False),
                               capture_output=True,
                               text=True,
                               timeout=timeout)
        except subprocess.TimeoutExpired:
            return dict(file=str(path),
                        sha256=sha,
                        status='BLOCKED',
                        reason='Verification timed out')
        if p.returncode:
            message = p.stderr.strip().splitlines()
            return dict(file=str(path),
                        sha256=sha,
                        status='BLOCKED',
                        reason=message[-1] if message else 'Worker failed')
        return dict(file=str(path), sha256=sha, **json.loads(p.stdout))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--config', required=True, type=Path)
    ap.add_argument('--job', type=Path)
    ap.add_argument('--output', required=True, type=Path)
    ap.add_argument('--timeout', type=float, default=15)
    ap.add_argument('files', nargs='+', type=Path)
    args = ap.parse_args()
    start = time.monotonic()
    events = []
    results = []

    def emit(stage, state, **extra):
        row = dict(stage=stage,
                   status=state,
                   elapsed_s=round(time.monotonic() - start, 5),
                   **extra)
        events.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)

    inputs = [args.config, *args.files] + ([args.job] if args.job else [])
    # Includes hardlinks, symlinks, input/config aliases, and existing report paths.
    if not fresh_output(args.output, inputs):
        emit('PREFLIGHT',
             'BLOCKED',
             reason='Output must be a fresh path separate from all inputs')
        return 2
    evidence = dict(version=VERSION,
                    engineering_release=False,
                    python=platform.python_version(),
                    scope='declared requirements only'
                    if args.job else 'structural checks only')
    try:
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            raise ValueError("Timeout must be positive and finite")
        if args.job and len(args.files) != 1:
            raise ValueError("Use one drawing per source-bound job")
        cfg, evidence['config_sha256'] = read_config(args.config)
        if not isinstance(cfg, dict) or set(cfg) - STRUCTURE_FIELDS:
            raise ValueError("Unknown structural configuration field")
        job = None
        if args.job:
            job, evidence['job_sha256'] = read_config(args.job)
            from service_job import validate
            validate(job)
        emit('PREFLIGHT', 'PASSED')
        for path in args.files:
            emit('VERIFY', 'RUNNING', file=str(path))
            t = time.monotonic()
            try:
                r = verify_file(path, cfg, job, args.timeout)
            except (OSError, ValueError) as exc:
                r = dict(file=str(path), status='BLOCKED', reason=str(exc))
            if job is None and r['status'] == 'PARTIAL_PASS':
                r['status'] = 'PASSED'
            r['elapsed_s'] = round(time.monotonic() - t, 5)
            results.append(r)
            emit('VERIFY', r['status'], file=str(path))
        states = {r['status'] for r in results}
        overall = next((v for v in ('BLOCKED', 'FAILED', 'REVIEW_REQUIRED',
                                    'PASS_DECLARED_SCOPE') if v in states),
                       'PARTIAL_PASS')
    except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
        overall = 'BLOCKED'
        emit('PREFLIGHT', overall, reason=str(exc))
    # A delivery event is only announced after the completed JSON is published.
    final = dict(stage='DELIVER',
                 status=overall,
                 elapsed_s=round(time.monotonic() - start, 5))
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        publish(
            args.output,
            dict(**evidence,
                 status=overall,
                 events=events + [final],
                 results=results))
    except OSError as exc:
        emit('DELIVER', 'BLOCKED', reason=str(exc))
        return 2
    print(json.dumps(final, ensure_ascii=False))
    return {
        'PASS_DECLARED_SCOPE': 0,
        'PARTIAL_PASS': 0,
        'FAILED': 1,
        'BLOCKED': 2,
        'REVIEW_REQUIRED': 3
    }[overall]


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--worker':
        cfg, job = json.load(sys.stdin)
        print(json.dumps(worker(sys.argv[2], cfg, job), allow_nan=False))
    else:
        sys.exit(main())
