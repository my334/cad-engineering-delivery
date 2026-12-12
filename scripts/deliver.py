"""Reconcile a source register with an independently pinned baseline before measuring the saved DXF."""
import argparse
import csv
import hashlib
import io
import math
from pathlib import Path
import re
import sys

from run import VERSION, decode_json, read_config, publish, verify_file, fresh_output, STRUCTURE_FIELDS
from service_job import validate, number


def require(ok, message):
    if not ok:
        raise ValueError(message)


def exact_keys(record, fields, label):
    require(
        isinstance(record, dict) and set(record) == set(fields),
        "Unexpected or missing fields in " + label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def register(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""),
                            strict=True)
    require(reader.fieldnames == ["id", "statement", "locator"],
            "Expected CSV header: id,statement,locator")
    rows = {}
    for row in reader:
        exact_keys(row, reader.fieldnames, "source record")
        require(all(isinstance(v, str) and v.strip() for v in row.values()),
                "Incomplete source record")
        key = row["id"]
        require(key not in rows, "Duplicate source ID " + key)
        rows[key] = row
    require(rows, "No source requirements")
    return rows


def structured_order(raw):
    order = decode_json(raw)
    fields = {"format", "units", "geometry_tolerance", "requirements"}
    if isinstance(order, dict) and "scope" in order:
        require(order["scope"] == "complete-modelspace", "Unknown source scope")
        fields.add("scope")
    if isinstance(order, dict) and "reference" in order:
        ref = order["reference"]
        exact_keys(ref, {"locator", "declared_sha256"}, "reference")
        require(isinstance(ref["locator"], str) and ref["locator"].strip()
                and isinstance(ref["declared_sha256"], str)
                and re.fullmatch("[a-f0-9]{64}", ref["declared_sha256"]), "Invalid order reference")
        fields.add("reference")
    if isinstance(order, dict) and "pending_review" in order:
        notes = order["pending_review"]
        require(isinstance(notes,list) and all(isinstance(s,str) and s.strip() for s in notes),
                "Invalid pending_review")
        fields.add("pending_review")
    exact_keys(order, fields,
               "source order")
    require(order["format"] == "cad-order-1",
            "Unsupported source order format")
    require(
        type(order["units"]) is int and 0 <= order["units"] <= 24,
        "Invalid source units")
    tol = order["geometry_tolerance"]
    require(
        number(tol, "Source tolerance") > 0,
        "Invalid source tolerance")
    require(
        isinstance(order["requirements"], list) and order["requirements"],
        "Empty source order")
    rows = {}
    ids = set()
    for r in order["requirements"]:
        require(
            isinstance(r, dict)
            and {"id", "statement", "locator", "checks"} <= set(r)
            and not set(r) -
            {"id", "statement", "locator", "checks", "open_question"},
            "Invalid source requirement")
        require(
            all(
                isinstance(r[k], str) and r[k].strip()
                for k in ("id", "statement", "locator")),
            "Incomplete source requirement")
        require(r["id"] not in rows and isinstance(r["checks"], list),
                "Duplicate or invalid source requirement")
        if "open_question" in r:
            require(
                isinstance(r["open_question"], str)
                and r["open_question"].strip(), "Empty open question")
        require(r["checks"] or "open_question" in r,
                "Source requirement has no evidence or question")
        for c in r["checks"]:
            require(
                isinstance(c, dict) and isinstance(c.get("id"), str)
                and c["id"].strip() and c["id"] not in ids, "Invalid source check ID")
            ids.add(c["id"])
        rows[r["id"]] = r
    return order, rows


def source_rows(raw, base):
    if not raw.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
        return register(raw)
    return reconcile_order(*structured_order(raw), base)


def same_json(left, right):
    """JSON booleans and numbers are distinct, including in nested point lists."""
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(same_json(v, right[k]) for k, v in left.items())
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(same_json(a, b) for a, b in zip(left, right))
    return isinstance(left, bool) == isinstance(right, bool) and left == right


def inventory_from_order(rows):
    """Only the complete-modelspace opt-in declares that all model objects are listed."""
    types = {"hole-grid": "CIRCLE", "line-set": "LINE", "circular-arc": "ARC", "path-outline": "LWPOLYLINE",
             "rounded-rectangle": "LWPOLYLINE", "straight-slot": "LWPOLYLINE", "bolt-circle": "CIRCLE",
             "circle-pattern": "CIRCLE", "hatch-boundary": "HATCH",
             "polyline-outline": "LWPOLYLINE", "linear-size": "DIMENSION", "feature-size": "DIMENSION", "diameter-size": "DIMENSION"}
    inventory = {}
    for row in rows.values():
        for rule in row["checks"]:
            kind = rule["kind"]
            if kind == "cut-clearance":
                continue
            require(kind in types and isinstance(rule.get("layer"), str),
                    "Complete modelspace requires a dedicated layer recipe")
            name = rule["layer"].casefold()
            require(name.strip() and name not in inventory, "Duplicate or empty dedicated layer")
            count = len(rule["centers"]) if kind == "circle-pattern" else 1
            if kind == "bolt-circle":
                count = rule["count"]
            if kind == "line-set":
                count = len(rule["segments"])
            if kind == "hole-grid":
                dims = rule["rows"], rule["columns"]
                require(all(type(n) is int and n > 0 for n in dims), "Invalid grid size")
                count = math.prod(dims)
            require(type(count) is int and count > 0, "Empty entity group")
            inventory[name] = {types[kind]: count}
    return inventory


def complete_structure(order, rows, cfg):
    if order.get("scope") != "complete-modelspace":
        return cfg
    expected = inventory_from_order(rows)
    cfg = dict(cfg)
    inventory = cfg.setdefault("modelspace_inventory", expected)
    require(isinstance(inventory,dict) and len(inventory)==len(expected)
            and same_json({k.casefold():v for k,v in inventory.items()}, expected),
            "Modelspace inventory differs from the source order")
    for field in ("editable_layers", "plottable_layers"):
        layers = cfg.setdefault(field,list(expected))
        require(isinstance(layers,list) and all(isinstance(n,str) for n in layers)
                and set(expected).issubset(n.casefold() for n in layers),
                "Incomplete " + field)
    return cfg


def reconcile_order(order, rows, base):
    job = base["job"]
    cfg = base["structure"]
    require(complete_structure(order, rows, cfg) == cfg, "Missing complete-modelspace coverage")
    require(
        order["units"] == cfg["insunits"]
        and order["geometry_tolerance"] == job["tolerance"]
        and job["tolerance"] == cfg["geometry_tolerance"],
        "Baseline units or tolerance differ from the source order")
    checks = {c["id"]: c for c in job["checks"]}
    for req in job["requirements"]:
        row = rows.get(req["id"])
        require(row is not None, "Unknown source requirement " + req["id"])
        source_rules = {c["id"]: c for c in row["checks"]}
        require(
            set(req.get("checks", [])) == set(source_rules)
            and req.get("open_question") == row.get("open_question"),
            "Assigned rule set differs from source: " + req["id"])
        for key, expected in source_rules.items():
            require(
                same_json(checks.get(key), expected),
                "Expected check differs from source: " + key)
    return rows


def map_handles(obj, resolve):
    """Visit the same symbolic slots when drafting bindings and compiling a job."""
    if isinstance(obj, list):
        return [map_handles(item, resolve) for item in obj]
    if not isinstance(obj, dict):
        return obj
    mapped = {}
    for key, value in obj.items():
        if key == "handle" or key.endswith("_handle"):
            mapped[key] = resolve(slot_name(value))
        elif key == "handles":
            require(isinstance(value, list), "Expected handle list")
            mapped[key] = [resolve(slot_name(item)) for item in value]
        else:
            mapped[key] = map_handles(value, resolve)
    return mapped


def slot_name(value):
    require(isinstance(value, str) and value.startswith("@") and len(value) > 1,
            "Baseline handle must be a symbolic @slot")
    return value[1:]


def compile_job(base, rows, binding):
    job = base["job"]
    exact_keys(binding, {"requirements", "handles"}, "bindings")
    ids = binding["requirements"]
    values = binding["handles"]
    require(
        isinstance(ids, list) and all(isinstance(i, str) for i in ids)
        and len(ids) == len(set(ids)), "Invalid assignment list")
    require(
        isinstance(values, dict) and all(
            isinstance(v, str) and re.fullmatch("[0-9A-Fa-f]+", v)
            for v in values.values()), "Invalid DXF handle mapping")
    reqs = job["requirements"]
    declared = {r["id"] for r in reqs}
    for name, keys in (("baseline", declared), ("execution assignments",
                                                set(ids))):
        missing = sorted(set(rows) - keys)
        extra = sorted(keys - set(rows))
        require(not missing and not extra,
                f"{name}: missing={missing}, unexpected={extra}")
    for r in reqs:
        require(r["source"] == rows[r["id"]]["locator"],
                "Source locator mismatch: " + r["id"])
    used = set()

    def bind(slot):
        require(slot in values, "Missing binding " + slot)
        used.add(slot)
        return values[slot]

    compiled = map_handles(job, bind)
    require(used == set(values),
            "Unused binding slots: " + str(sorted(set(values) - used)))
    validate(compiled)
    return compiled


def load_contract(args, report):
    require(
        math.isfinite(args.timeout) and args.timeout > 0, "Invalid timeout")
    base, actual = read_config(args.baseline)
    report["baseline_sha256"] = actual
    require(actual == args.baseline_sha256.lower(),
            "Baseline digest differs from the independent release record")
    exact_keys(
        base,
        {"version", "source_sha256", "document_sha256", "structure", "job"},
        "baseline")
    require(base["version"] == "cad-baseline-1", "Unknown baseline format")
    structure = base["structure"]
    require(
        isinstance(structure, dict) and not set(structure) - STRUCTURE_FIELDS,
        "Unknown structural rule")
    raw = args.source.read_bytes()
    report["source_sha256"] = digest(raw)
    require(report["source_sha256"] == base["source_sha256"],
            "Source register revision mismatch")
    expected = base["document_sha256"]
    if expected is not None or args.document is not None:
        require(args.document is not None and isinstance(expected, str),
                "Original reference document required and must be pinned")
        with args.document.open("rb") as stream:
            report["document_sha256"] = hashlib.file_digest(
                stream, "sha256").hexdigest()
        require(report["document_sha256"] == expected,
                "Original document revision mismatch")
    rows = source_rows(raw, base)
    if raw.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
        order = decode_json(raw)
        if order.get("pending_review"):
            report["pending_review"] = order["pending_review"]
        if order.get("reference"):
            require(expected == order["reference"]["declared_sha256"], "Original order reference not pinned")
    report["source_ids"] = list(rows)
    bindings, report["bindings_sha256"] = read_config(args.bindings)
    job = compile_job(base, rows, bindings)
    return rows, structure, job


def execute(args, report):
    rows, structure, job = load_contract(args, report)
    measured = verify_file(args.drawing, structure, job, args.timeout)
    report["drawing"] = measured
    result = measured["status"]
    report[
        "status"] = "BASELINE_CHECKS_PASSED" if result == "PASS_DECLARED_SCOPE" else result
    if report.get("pending_review") and report["status"] == "BASELINE_CHECKS_PASSED":
        report["status"] = "REVIEW_REQUIRED"
    decisions = {r["id"]: r for r in measured.get("requirements", [])}
    report["requirements"] = [
        dict(**row, verification=decisions.get(key)) for key, row in rows.items()
    ]


def verification_report(args):
    report = {
        "version":
        VERSION,
        "status":
        "BLOCKED",
        "engineering_release":
        False,
        "scope":
        "registered source requirements; final release is a separate project decision"
    }
    try:
        execute(args, report)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError,
            OSError, csv.Error, ImportError) as exc:
        report.update(status="BLOCKED", reason=str(exc))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "baseline", "bindings", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--document", type=Path)
    parser.add_argument("--baseline-sha256", required=True)
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("drawing", type=Path)
    args = parser.parse_args()
    inputs = [args.source, args.baseline, args.bindings, args.drawing
              ] + ([args.document] if args.document else [])
    if not fresh_output(args.output, inputs):
        print("Output must be a new file distinct from inputs",
              file=sys.stderr)
        return 2
    report = verification_report(args)
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        publish(args.output, report)
    except OSError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(report["status"])
    return {
        "BASELINE_CHECKS_PASSED": 0,
        "FAILED": 1,
        "BLOCKED": 2,
        "REVIEW_REQUIRED": 3
    }[report["status"]]


if __name__ == "__main__":
    sys.exit(main())
