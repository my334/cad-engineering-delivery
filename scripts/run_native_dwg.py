"""Run a reviewed order CADPlan in a new Windows AutoCAD document and verify its readback."""
import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import ezdxf

from deliver import load_contract, require, same_json, verification_report
from order_cadplan import compile_order, validate_plan
from run import publish, read_config


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def owned_document(document):
    try:
        yield document
    finally:
        # Close only the COM object returned by this run's Add/Open call.
        document.Close(False)


class HostUnavailable(RuntimeError):
    """Only before any native document is created or modified."""


def host_roundtrip(plan, directory, template, report):
    if os.getenv("CAD_SKILL_NO_COM") == "1":
        raise HostUnavailable("Windows COM environment unavailable")
    if sys.platform != "win32":
        raise HostUnavailable("Native DWG execution requires Windows AutoCAD")
    from companion import load_dsl
    execute_cad_plan = load_dsl().execute_cad_plan
    try:
        import pythoncom
        from win32com.client import VARIANT
        from src.cad_controller import bound_drawing, get_controller
        from src.cad_tools import utility_tools  # Preflight packaging before touching a document.
    except ImportError as exc:
        raise HostUnavailable(f"Windows COM dependency missing: {exc}") from exc

    os.environ["CAD_MCP_WORKSPACE_ROOT"] = str(directory)
    ctrl = get_controller()
    if not ctrl.connect():
        raise HostUnavailable("Cannot connect to running AutoCAD")
    app = ctrl.acad
    report["native_readback"] = "IN_PROGRESS"
    report["autocad_version"] = str(app.Version)
    dwg, dxf = directory / "candidate.dwg", directory / "reopened.dxf"
    insunits = plan["variables"]["insunits"]
    docs = app.Documents
    with TemporaryDirectory(dir=directory) as stage:
        doc = docs.Add(str(template.resolve())) if template else docs.Add()
        with owned_document(doc):
            require(doc.ModelSpace.Count == 0, "The new drawing template must have empty modelspace")
            doc.SetVariable("INSUNITS", VARIANT(pythoncom.VT_I2, insunits))
            require(doc.GetVariable("INSUNITS") == insunits, "AutoCAD did not apply the order INSUNITS")
            working = Path(stage) / "working.dwg"
            doc.SaveAs(str(working))
            require(Path(doc.FullName) == working, "Unexpected working document")
            with bound_drawing(doc):
                result = execute_cad_plan(plan, allow_modify=True, transactional=True,
                                          rollback_on_error=True, validate_after_plan=False)
            publish(directory / "execution.json", result)
            require(result["ok"], result["message"])
            data = result["data"]
            require(data["transaction_status"]["ok"] and data["end_transaction_status"]["ok"],
                    "AutoCAD did not confirm the plan undo group")
            require(len(data["results"]) == len(plan["steps"]), "Incomplete native execution")
            report["executed_steps"] = len(data["results"])
            doc.Regen(1)
            doc.SaveAs(str(dwg))
            require(Path(doc.FullName) == dwg and doc.Saved, "AutoCAD did not save the candidate path")
    with dwg.open("rb") as stream:
        require(re.fullmatch(rb"AC10[0-9]{2}", stream.read(6)), "Missing native DWG signature")
    report["dwg_sha256"] = file_hash(dwg)
    with owned_document(docs.Open(str(dwg), True)) as reopened:
        require(Path(reopened.FullName) == dwg and reopened.ReadOnly, "Wrong DWG or open mode on readback")
        report["reopened_insunits"] = reopened.GetVariable("INSUNITS")
        require(report["reopened_insunits"] == insunits, "Reopened DWG units differ from the order")
        report["reopened_entities"] = reopened.ModelSpace.Count
        with bound_drawing(reopened):
            exported = ctrl.export_drawing(str(dxf), "DXF")
        require(exported["success"], exported["message"])
    require(file_hash(dwg) == report["dwg_sha256"], "DWG changed during readback")
    saved = ezdxf.readfile(dxf)
    require(saved.header.get("$INSUNITS") == insunits, "DXF readback units differ from reopened DWG")
    require(len(saved.modelspace()) == report["reopened_entities"], "DXF readback entity count differs")
    report["readback_sha256"] = file_hash(dxf)
    report["native_readback"] = "COMPLETED"


def independent_acceptance(args, directory, report):
    report["order_acceptance"] = "IN_PROGRESS"
    output = directory / "acceptance.json"
    cmd = [sys.executable, str(Path(__file__).with_name("deliver.py")),
           "--source", str(args.source), "--baseline", str(args.baseline),
           "--baseline-sha256", args.baseline_sha256, "--bindings", str(args.bindings),
           "--timeout", str(args.timeout), "--output", str(output)]
    if args.document:
        cmd.extend(["--document", str(args.document)])
    process = subprocess.run([*cmd, str(directory / "reopened.dxf")], check=False)
    result, report["acceptance_sha256"] = read_config(output)
    if process.returncode == 0:
        require(result["status"] == "BASELINE_CHECKS_PASSED"
                and result["source_sha256"] == report["source_sha256"]
                and result["bindings_sha256"] == report["bindings_sha256"]
                and result["drawing"]["sha256"] == report["readback_sha256"]
                and file_hash(directory / "reopened.dxf") == report["readback_sha256"]
                and file_hash(directory / "candidate.dwg") == report["dwg_sha256"],
                "The independent report does not identify this source and drawing pair")
    report["order_acceptance"] = result["status"]
    return process.returncode


def run(args, directory, report):
    raw = args.source.read_bytes()
    plan, report["plan_sha256"] = read_config(args.plan)
    require(same_json(plan, compile_order(raw)), "Reviewed plan differs from the source order or compiler")
    report["companion"] = validate_plan(plan)
    report["plan_validation"] = "VALIDATED_AND_DRY_RUN"
    load_contract(args, report)
    require(not report.get("pending_review"), "Resolve order review notes before native execution")
    require(report["source_sha256"] == plan["variables"]["source_sha256"], "Order changed during intake")
    try:
        host_roundtrip(plan, directory, args.template, report)
    except HostUnavailable as exc:
        if getattr(args, "fallback_dxf", False) and report["native_readback"] == "NOT_TESTED":
            from draw_from_order import generate
            drawing = directory / "fallback.dxf"
            generate(args.source, drawing, order_bytes=raw)
            review = verification_report(argparse.Namespace(**vars(args), drawing=drawing))
            if review["status"] == "BASELINE_CHECKS_PASSED":
                require(all(review.get(k) == report[k] for k in
                            ("source_sha256", "bindings_sha256", "baseline_sha256"))
                        and review["drawing"]["sha256"] == file_hash(drawing),
                        "Fallback verification evidence changed")
            publish(directory / "fallback-acceptance.json", review)
            report["fallback_dxf"] = dict(file=drawing.name, sha256=file_hash(drawing),
                                          acceptance=review["status"], reason=str(exc))
            print(f"DXF only: {drawing} ({review['status']}). Native DWG remains NOT_TESTED.")
        raise
    return independent_acceptance(args, directory, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "plan", "run-dir", "baseline", "bindings"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--baseline-sha256", required=True)
    parser.add_argument("--document", type=Path)
    parser.add_argument("--template", type=Path, help="Blank AutoCAD drawing template")
    parser.add_argument("--timeout", type=float, default=20, help="Independent DXF verification timeout")
    parser.add_argument("--fallback-dxf", action="store_true", help="On missing host, check a separate DXF and keep exit code 2")
    parser.add_argument("--execute", action="store_true", required=True, help="Create a native drawing")
    args = parser.parse_args()
    directory = args.run_dir.resolve()
    try:
        directory.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        print(f"Choose a new run directory: {exc}", file=sys.stderr)
        return 2
    report = dict(plan_validation="NOT_TESTED", native_readback="NOT_TESTED",
                  order_acceptance="NOT_TESTED", engineering_release=False)
    try:
        code = run(args, directory, report)
    except Exception as exc:
        code = 2
        for key in ("native_readback", "order_acceptance"):
            if report[key] == "IN_PROGRESS":
                report[key] = "BLOCKED"
        report.update(error=f"{type(exc).__name__}: {exc}")
        print(report["error"], file=sys.stderr)
    report["exit_code"] = code
    publish(directory / "host-report.json", report)
    print(f"Native readback: {report['native_readback']}. Order acceptance: {report['order_acceptance']}.")
    return code


if __name__ == "__main__":
    sys.exit(main())
