"""Produce baseline drafts or assignment templates from the customer's typed numeric order."""
import argparse
import hashlib
from pathlib import Path
import sys

from deliver import digest, require, source_rows, structured_order, compile_job
from run import STRUCTURE_FIELDS, publish, read_config


def prepare(source, document=None, structure=None):
    raw = source.read_bytes()
    order, rows = structured_order(raw)
    tol = order["geometry_tolerance"]
    cfg = {"insunits": order["units"], "geometry_tolerance": tol}
    if structure is not None:
        cfg, _ = read_config(structure)
        require(
            isinstance(cfg, dict) and not set(cfg) - STRUCTURE_FIELDS,
            "Unknown structural field")
    job = {"requirements": [], "checks": [], "tolerance": tol}
    slots = {}

    def enumerate_slots(obj):
        if isinstance(obj, list):
            for val in obj:
                enumerate_slots(val)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k == "handles" or k == "handle" or k.endswith("_handle"):
                    values = v if k == "handles" else [v]
                    require(isinstance(values, list),
                            "Expected symbolic handle list")
                    for val in values:
                        require(
                            isinstance(val, str) and len(val) > 1
                            and val[0] == "@", "Expected a symbolic @slot")
                        slots[val[1:]] = None
                else:
                    enumerate_slots(v)

    for key, r in rows.items():
        req = {
            "id": key,
            "source": r["locator"],
            "checks": [c["id"] for c in r["checks"]]
        }
        if "open_question" in r: req["open_question"] = r["open_question"]
        job["checks"].extend(r["checks"])
        job["requirements"].append(req)
        enumerate_slots(r["checks"])
    doc_digest = None
    if document:
        with document.open("rb") as stream:
            doc_digest = hashlib.file_digest(stream, "sha256").hexdigest()
    base = {
        "version": "cad-baseline-1",
        "source_sha256": digest(raw),
        "document_sha256": doc_digest,
        "structure": cfg,
        "job": job
    }
    # Verify the draft schema with temporary handle values, never emit them as drawing evidence.
    compile_job(base, source_rows(raw, base), {
        "requirements": list(rows),
        "handles": {
            s: "F"
            for s in slots
        }
    })
    return base, {"requirements": list(rows), "handles": slots}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--document", type=Path)
    ap.add_argument("--structure", type=Path)
    ap.add_argument("--emit", choices=("baseline", "bindings"), required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    try:
        baseline, bindings = prepare(a.source, a.document, a.structure)
        a.output.parent.mkdir(parents=True, exist_ok=True)
        publish(a.output, baseline if a.emit == "baseline" else bindings)
        if a.emit == "baseline":
            print("Draft for independent review. SHA256",
                  digest(a.output.read_bytes()))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
