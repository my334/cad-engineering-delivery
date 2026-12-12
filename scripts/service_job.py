"""Contract and aggregation for a single drawing. Every declared requirement must be accounted for."""

import sys


CHECK_FIELDS = {
    **dict.fromkeys(("single", "continuous", "opening"), frozenset(("layer", "a", "b"))),
    "tangent": {"arc_handle", "line_handle", "endpoint", "angular_tolerance_deg"},
    "dimension": {"handle", "measurement", "anchors", "display"},
    "shared_span": {"measurement", "views"},
    "view_edge": {"layers", "origin", "x_axis", "handedness", "a", "b", "presence"},
    "feature-size": {"layer", "feature_layer", "quantity", "offset"},
    "cut-clearance": {"boundary_layer", "cut_layers", "minimum"},
    "rounded-rectangle": {"layer", "origin", "width", "height", "radius"},
    "straight-slot": {"layer", "center", "length", "width", "angle_deg"},
    "bolt-circle": {"layer", "center", "pitch_diameter", "hole_diameter", "count", "start_deg"},
    "hole-grid": {"layer", "origin", "columns", "rows", "pitch_x", "pitch_y", "angle_deg", "diameter"},
    "line-set": {"layer", "segments", "linetype"},
    "circular-arc": {"layer", "center", "radius", "start_deg", "sweep_deg"},
    "path-outline": {"layer", "vertices"},
    "polyline-outline": {"layer", "vertices"},
    "linear-size": {"layer", "anchors", "axis", "line_position", "measurement"},
    "diameter-size": {"layer", "feature_layer", "center", "rim", "measurement"},
    "circle-pattern": {"layer", "centers", "diameter"},
    "hatch-boundary": {"layer", "vertices", "pattern"},
    "projection-angle": {"front_handle", "plan_handle", "mode", "degrees", "tolerance_deg",
                         "text_handle", "prefix", "suffix", "dimension_handle"},
    "radius-dimension": {"handle", "feature_handle", "center", "radius", "display"},
    "angular-dimension": {"handle", "vertex", "ray_points", "degrees", "tolerance_deg", "display"},
}


OPTIONAL_FIELDS = {
    "dimension": {"display"},
    "view_edge": {"handedness", "presence"},
    "radius-dimension": {"display"},
    "angular-dimension": {"display"},
    "projection-angle": {"text_handle", "dimension_handle", "prefix", "suffix"},
}


def number(value, name):
    if type(value) not in (int, float) or not -sys.float_info.max <= value <= sys.float_info.max:
        raise ValueError(f"{name} must be a finite number")
    return value


def validate(job):
    if not isinstance(
            job, dict) or set(job) - {'requirements', 'checks', 'tolerance'}:
        raise ValueError("Job accepts requirements, checks and tolerance")
    if not isinstance(job.get('checks'), list) or not isinstance(
            job.get('requirements'), list) or not job['requirements']:
        raise ValueError(
            "A job needs a checks list and a nonempty requirements list")

    def ids(rows):
        values = [r['id'] for r in rows]
        if any(not isinstance(i, str) or not i.strip()
               for i in values) or len(set(values)) != len(values):
            raise ValueError("IDs must be nonempty and unique")
        return set(values)

    known = ids(job['checks'])
    ids(job['requirements'])
    assigned = set()
    for check in job['checks']:
        kind = check.get('kind')
        if not isinstance(kind, str) or not kind:
            raise ValueError("Each check needs a kind")
        if kind in CHECK_FIELDS and set(check) - CHECK_FIELDS[kind] - {'id', 'kind'}:
            raise ValueError("Unknown field on " + check['id'])
        if kind in CHECK_FIELDS:
            missing = CHECK_FIELDS[kind] - OPTIONAL_FIELDS.get(kind, set()) - check.keys()
            if kind == "projection-angle" and "text_handle" in check:
                missing.update({"prefix", "suffix"} - check.keys())
            if missing:
                raise ValueError(f"{check['id']}: missing {', '.join(sorted(missing))}")
    for r in job['requirements']:
        if set(r) - {'id', 'source',
                     'checks', 'open_question'} or not isinstance(
                         r.get('source'), str) or not r['source'].strip():
            raise ValueError("Each requirement needs an independent source")
        refs = r.get('checks', [])
        if not isinstance(refs, list) or not all(
                isinstance(k, str) for k in refs) or set(refs) - known:
            raise ValueError("Requirement references an unknown check")
        if len(refs) != len(set(refs)):
            raise ValueError("Duplicate check in a requirement")
        if 'open_question' in r and (not isinstance(r['open_question'], str)
                                     or not r['open_question'].strip()):
            raise ValueError("open_question must state the unresolved feature")
        if not refs and 'open_question' not in r:
            raise ValueError("Requirement needs checks or an open question")
        assigned.update(refs)
    if assigned != known: raise ValueError("Unassigned check in job")
    if number(job['tolerance'], 'tolerance') <= 0:
        raise ValueError("Positive geometry tolerance required")


def assess(doc, job):
    from verify_geometry import check
    validate(job)
    local = check(doc, job)['checks'] if job['checks'] else []
    outcomes = {c['id']: c['status'] for c in local}
    decisions = []
    for r in job['requirements']:
        statuses = [outcomes[i] for i in r.get('checks', [])]
        if 'FAIL' in statuses: status = 'FAIL'
        elif 'open_question' in r or any(s != 'PASS' for s in statuses):
            status = 'REVIEW_REQUIRED'
        else:
            status = 'PASS'
        decisions.append({**r, 'status': status})
    return {'local_checks': local, 'requirements': decisions}
