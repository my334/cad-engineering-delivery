"""Contract and aggregation for a single drawing. Every declared requirement must be accounted for."""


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
    fields = {
        'single': {'layer', 'a', 'b'},
        'continuous': {'layer', 'a', 'b'},
        'opening': {'layer', 'a', 'b'},
        'tangent':
        {'arc_handle', 'line_handle', 'endpoint', 'angular_tolerance_deg'},
        'dimension': {'handle', 'measurement', 'anchors', 'display'},
        'shared_span': {'measurement', 'views'},
        'view_edge':
        {'layers', 'origin', 'x_axis', 'handedness', 'a', 'b', 'presence'},
    }
    from engineering_features import RULES
    fields.update({k: pair[1] for k, pair in RULES.items()})
    for check in job['checks']:
        kind = check.get('kind')
        if not isinstance(kind, str) or not kind:
            raise ValueError("Each check needs a kind")
        if kind in fields and set(check) - fields[kind] - {'id', 'kind'}:
            raise ValueError("Unknown field on " + check['id'])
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
    from features import number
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
