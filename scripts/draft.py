"""Build a cad-order-1 or a trusted drafting job, measure the saved DXF and publish its preview."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from deliver import verification_report
from draw_from_order import generate
from measurements import evaluate
from run import VERSION, decode_json

import ezdxf
from ezdxf.addons.drawing import Frontend, RenderContext, layout
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
from ezdxf.addons.drawing.pymupdf import PyMuPdfBackend
from ezdxf.disassemble import recursive_decompose
from ezdxf.fonts import fonts
from fontTools.ttLib import TTFont, TTLibError
import pymupdf


GEOMETRY = {"LINE", "ARC", "CIRCLE", "ELLIPSE", "LWPOLYLINE", "POLYLINE", "SPLINE",
            "HATCH", "SOLID", "TRACE", "3DFACE", "XLINE", "RAY"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run_step(script, dxf):
    env = os.environ.copy()
    env.pop("PYTHONOPTIMIZE", None)
    env["PYTHONIOENCODING"] = "utf-8"
    process = subprocess.run([sys.executable, str(script), str(dxf)], cwd=script.parent,
                             env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=180)
    if process.returncode:
        raise ValueError(f"{script.name} exited {process.returncode}\n{process.stdout}\n{process.stderr}")
    return process.stdout.strip()


def use_preview_face(context, style, file, index, chars, folder):
    if index < 0:
        raise ValueError("Font face indices start at zero.")
    with file.open("rb") as stream:
        collection = stream.read(4) == b"ttcf"
    if not collection and index != 0:
        raise ValueError(f"{file.name}: a single-face font has index 0.")
    with TTFont(file, fontNumber=index) as font:
        cmap = font.getBestCmap() or {}
        missing = sorted(char for char in chars if ord(char) not in cmap)
        if missing:
            raise ValueError(f"{style}: glyphs missing in selected preview face: {''.join(missing)}")
        family = font["name"].getDebugName(1)
        extension = ".otf" if font.sfntVersion == "OTTO" else ".ttf"
        with tempfile.NamedTemporaryFile(dir=folder, prefix="preview-face-", suffix=extension, delete=False) as tmp:
            target = Path(tmp.name)
        font.save(target)
    fonts.font_manager.scan_folder(folder)
    context.fonts[style] = fonts.font_manager.get_font_face(target.name)
    return {"file": file.name, "face_index": index, "family": family}


def render(doc, target, overrides, font_dir, *, pdf=None, report=None, caption=None):
    model = doc.modelspace()
    context = RenderContext(doc)
    chars_by_style = defaultdict(set)
    has_geometry = False
    for entity in recursive_decompose(model):
        kind = entity.dxftype()
        has_geometry |= kind in GEOMETRY
        if kind in {"TEXT", "MTEXT", "ATTRIB", "ATTDEF"}:
            style = entity.dxf.style.lower()
            value = entity.plain_text()
            chars_by_style[style].update(c for c in value if c.isprintable() and not c.isspace())
    if not has_geometry:
        raise ValueError("Model space has no native planar drawing geometry.")
    unused = overrides.keys() - chars_by_style.keys()
    if unused:
        raise ValueError("Unused preview font style: " + ", ".join(sorted(unused)))
    used = {}
    for style, chars in chars_by_style.items():
        requested = doc.styles.get(style).dxf.font
        face = context.fonts[style]
        used[style] = {"declared": requested, "preview_face": face.filename}
        if style in overrides:
            file, index = overrides[style]
        else:
            non_ascii = {ord(c) for c in chars if ord(c) >= 128}
            if not non_ascii:
                continue
            # Use a glyph-checked fallback for Unicode text when the system face lacks it.
            if face.filename.lower().endswith((".ttf", ".ttc", ".otf")):
                actual = fonts.font_manager.get_ttf_font(face.filename)
                if non_ascii <= (actual.getBestCmap() or {}).keys():
                    continue
            file = font_dir / "DroidSansFallback.ttf"
            if not file.exists():
                file.write_bytes(pymupdf.Font(fontname="china-s").buffer)
            index = 0
        used[style]["preview_face"] = use_preview_face(context, style, file, index, chars, font_dir)

    backend = PyMuPdfBackend()
    config = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK)
    Frontend(context, backend, config).draw_layout(model)
    box = backend.player().bbox()
    if not box.has_data:
        raise ValueError("The drawing produced no visible marks.")
    width, height = (260, 190) if box.size.x >= box.size.y else (190, 260)
    page = layout.Page(width, height, margins=layout.Margins.all(6))
    image = backend.get_pixmap_bytes(page, fmt="png", dpi=180)
    if not image or pymupdf.Pixmap(image).is_unicolor:
        raise ValueError("The whole-sheet preview is empty.")
    target.write_bytes(image)
    if pdf:
        from print_sheet import plot
        path = target.with_name("drawing.pdf")
        result = plot(model, context, config, path, *pdf, caption=caption, drawing_hash=report["drawing_sha256"])
        report["pdf"] = dict(**result, sha256=digest(path))
    return used


def input_label(path, folder):
    try:
        return os.path.relpath(path, folder)
    except ValueError:
        # Windows permits a source document on a different drive.
        return str(path)


def build(job, output, overrides, contract=None, opening_contract=None, reference_document=None,
          *, freecad=False, step_thickness=None, pdf=None, strict_review=False, caption=None):
    job = job.resolve(strict=True)
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Output already exists: {output}. Choose a new revision directory.")
    structured = job.is_file()
    folder = job.parent if structured else job
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {"version": VERSION, "status": "failed", "measurements": [],
              "workflow": "order" if structured else "reference",
              "engineering_release": False, "engineering": None,
              "opening_review": {"status": "NOT_REQUESTED"}}
    spec_bytes = None
    spec = None
    try:
        if caption and not pdf:
            raise ValueError("--caption requires --pdf")
        if not structured and (freecad or step_thickness is not None):
            raise ValueError("FreeCAD comparison and STEP extrusion require a structured order")
        if structured:
            paths = [job]
            order_bytes = job.read_bytes()
            from deliver import structured_order
            order, _ = structured_order(order_bytes)
        else:
            draw, check = job / "draw.py", job / "check.py"
            for script in (draw, check):
                if not script.is_file():
                    raise FileNotFoundError(script)
            spec_path = job / "spec.json"
            paths = [draw, check]
            if (job / "source.md").is_file():
                paths.append(job / "source.md")
            if spec_path.exists():
                spec_bytes = spec_path.read_bytes()
                spec = decode_json(spec_bytes)
                if not isinstance(spec, dict):
                    raise ValueError("Expected a specification object")
                paths.append(spec_path)
        source_info = order if structured else (spec or {})
        reference = source_info.get("reference", {})
        pending = source_info.get("pending_review", [])
        if not isinstance(pending, list) or any(not isinstance(s, str) or not s.strip() for s in pending):
            raise ValueError("pending_review must contain nonempty review notes")
        pending = list(pending)
        if spec:
            for r in spec["requirements"]:
                if r["basis"] == "estimated":
                    pending.append(f"{r['id']} {r['label']} 为估计值，需复核原始依据")
        elif not structured:
            pending.append("未提供 spec.json，分题脚本以外的要求尚未登记。")
        report["pending_review"] = pending
        if reference:
            report["reference"] = {key: value for key, value in reference.items() if key != "verified_sha256"}
        source = None
        if reference_document is not None:
            if not reference.get("declared_sha256"):
                raise ValueError("--reference-document requires a declared SHA-256")
            source = Path(reference_document).resolve(strict=True)
        elif "file" in reference:
            source = job / reference["file"]
        if source is not None:
            paths.append(source)
        inputs = {path: digest(path) for path in paths}
        if structured:
            inputs[job] = hashlib.sha256(order_bytes).hexdigest()
        if spec_bytes is not None:
            inputs[spec_path] = hashlib.sha256(spec_bytes).hexdigest()
        if opening_contract is not None:
            report["opening_review"] = {"status": "NOT_TESTED"}
            from opening_review import read_register, review
            register_path, pin, image_path = opening_contract
            register_path, image_path = register_path.resolve(strict=True), image_path.resolve(strict=True)
            register = read_register(register_path, pin, image_path)
            inputs[register_path] = pin.lower()
            inputs[image_path] = register["image_sha256"]
        report["inputs_sha256"] = {input_label(p, folder): v for p, v in inputs.items()}
        if source is not None:
            if inputs[source] != reference.get("declared_sha256"):
                raise ValueError("Reference source hash mismatch")
            report["reference"] = dict(reference, file=input_label(source, folder), verified_sha256=inputs[source])
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
            stage = Path(tmp) / "result"
            stage.mkdir()
            if spec_bytes is not None:
                (stage / "spec.json").write_bytes(spec_bytes)
            dxf = stage / "drawing.dxf"
            if structured:
                report["precision"] = {}
                generate(job, dxf, measurements=report["measurements"], precision=report["precision"],
                         order_bytes=order_bytes)
                (stage / "order.json").write_bytes(order_bytes)
                report["order_sha256"] = inputs[job]
                report["scope"] = order.get("scope", "declared-features")
            else:
                run_step(draw, dxf)
            drawing_hash = digest(dxf)
            doc = ezdxf.readfile(dxf)
            audit = doc.audit()
            if audit.errors or audit.fixes:
                raise ValueError(f"Saved DXF needs repair: {len(audit.errors)} errors, {len(audit.fixes)} fixes.")
            report["drawing_sha256"] = drawing_hash
            if spec is not None:
                evaluate(doc, spec, report["measurements"])
            if structured:
                report["job_readback"] = "Saved DXF checked against source order"
            else:
                report["job_readback"] = run_step(check, dxf)
                report["draw_script_sha256"] = inputs[draw]
                report["check_script_sha256"] = inputs[check]
            if digest(dxf) != drawing_hash:
                raise ValueError("The readback checker modified the drawing.")
            from annotation_review import review_annotations
            report["annotation_review"] = review_annotations(doc)
            if report["annotation_review"]["status"] == "REVIEW_REQUIRED":
                pending.append("文字可能重叠或无法量测，按 annotation_review 中的实体句柄复核。")
            if reference and "verified_sha256" not in report.get("reference",{}):
                pending.append("仅有原件声明，本次未核实原文件摘要。")
            if opening_contract is not None:
                evidence = review(doc, register)
                report["opening_review"] = dict(evidence, register_sha256=pin.lower(), drawing_sha256=drawing_hash)
                if evidence["status"] != "PASSED":
                    raise ValueError("Opening review: " + evidence["status"])
            if contract is not None:
                evidence = verification_report(argparse.Namespace(**contract, drawing=dxf))
                report["engineering"] = evidence
                measured = evidence.get("drawing")
                if measured is not None:
                    measured["file"] = dxf.name
                    if measured["sha256"] != drawing_hash:
                        raise ValueError("Engineering evidence refers to a different DXF")
                if evidence["status"] != "BASELINE_CHECKS_PASSED":
                    raise ValueError(evidence.get("reason", evidence["status"]))

            if freecad:
                from capabilities import confirm_geometry
                report["freecad"] = {"status":"BLOCKED"}
                evidence = confirm_geometry(dxf,order)
                report["freecad"] = dict(**evidence,drawing_sha256=drawing_hash)
                if not evidence["passed"]:
                    raise ValueError("FreeCAD edge comparison failed")
            if step_thickness is not None:
                from solid import build_step
                report["step"] = {"status":"BLOCKED"}
                step = stage / "model.step"
                result = build_step(dxf,step,order,step_thickness)
                report["step"] = dict(**result,sha256=digest(step),drawing_sha256=drawing_hash)
                if result["status"] != "PASS":
                    raise ValueError("STEP profile, thickness or volume mismatch")
            font_dir = Path(tmp) / "fonts"
            font_dir.mkdir()
            preview = stage / "preview.png"
            resolved = render(doc, preview, overrides, font_dir, pdf=pdf, report=report, caption=caption)
            report.update({
                "drawing_sha256": drawing_hash, "preview_sha256": digest(preview),
                "model_units": doc.units, "modelspace": dict(Counter(e.dxftype() for e in doc.modelspace())),
                "preview_fonts": resolved,
            })
            if any(digest(path) != sha for path, sha in inputs.items()):
                raise ValueError("Job inputs changed during drawing or readback")
            report["review_status"] = "REVIEW_REQUIRED" if pending else "DECLARED_CHECKS_PASSED"
            if strict_review and pending:
                raise ValueError("Review required: " + " / ".join(pending))
            if structured and (stage / "order.json").read_bytes() != order_bytes:
                raise ValueError("Final order snapshot changed during review")
            if digest(dxf) != drawing_hash or (spec_bytes is not None and (stage / "spec.json").read_bytes() != spec_bytes):
                raise ValueError("Final drawing or specification changed during review")
            report["status"] = "passed"
            (stage / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
            stage.rename(output)
    except Exception as exc:
        report.update(status="failed", error=str(exc))
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                         prefix=output.name + ".failed-", suffix=".json",
                                         delete=False) as failure:
            json.dump(report, failure, ensure_ascii=False, indent=2)
        raise ValueError(f"{exc}\n诊断报告 {failure.name}") from exc
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path, help="cad-order-1 file or directory containing draw.py and check.py")
    parser.add_argument("output", type=Path, help="directory for this revision")
    parser.add_argument("--freecad", action="store_true", help="Require second-reader geometry comparison (mm orders)")
    parser.add_argument("--step-thickness", type=float, help="Extrude verified plate, through cuts only, thickness in mm")
    parser.add_argument("--pdf", nargs=2, metavar=("PAPER","SCALE"), help="Vector PDF, e.g. --pdf A4 1:1")
    parser.add_argument("--caption", nargs=2, metavar=("TITLE", "SCOPE"), help="Optional PDF frame with title and scope")
    parser.add_argument("--strict-review", action="store_true", help="Withhold output if review notes remain")
    parser.add_argument("--reference-document", type=Path,
                        help="source document matching the SHA-256 declared in the reference job")
    parser.add_argument("--font", nargs=3, action="append", default=[], metavar=("STYLE", "FONT_FILE", "FACE_INDEX"))
    group = parser.add_argument_group("independent engineering baseline")
    group.add_argument("--source", type=Path, help="source register (defaults to the positional order for order jobs)")
    group.add_argument("--baseline", type=Path)
    group.add_argument("--baseline-sha256", help="digest from the independent baseline owner")
    group.add_argument("--bindings", type=Path)
    group.add_argument("--document", type=Path)
    group.add_argument("--timeout", type=float, help="engineering readback timeout in seconds (default 20)")
    group = parser.add_argument_group("independent source-image opening review")
    group.add_argument("--openings", type=Path, help="independent opening-register-1 or opening-register-2 JSON")
    group.add_argument("--openings-sha256", help="independently retained register digest")
    group.add_argument("--opening-image", type=Path, help="registered PNG page")
    args = parser.parse_args()
    opening_contract = (args.openings, args.openings_sha256, args.opening_image)
    if any(v is not None for v in opening_contract) and not all(opening_contract):
        parser.error("Opening review requires --openings, --openings-sha256 and --opening-image")
    if args.openings is None:
        opening_contract = None
    contract = None
    if any(value is not None for value in (args.baseline, args.baseline_sha256, args.source,
                                            args.bindings, args.document, args.timeout)):
        source = args.source or (args.job if args.job.is_file() else None)
        if not all((source, args.baseline, args.baseline_sha256, args.bindings)):
            parser.error("Engineering verification requires source, baseline, baseline SHA-256 and bindings")
        contract = dict(source=source, baseline=args.baseline, baseline_sha256=args.baseline_sha256,
                        bindings=args.bindings, document=args.document,
                        timeout=20 if args.timeout is None else args.timeout)
    try:
        overrides = {style.lower(): (Path(path).resolve(strict=True), int(index))
                     for style, path, index in args.font}
        if len(overrides) != len(args.font):
            raise ValueError("Duplicate font mapping for the same style.")
        print(build(args.job, args.output, overrides, contract, opening_contract, args.reference_document,
                    freecad=args.freecad,step_thickness=args.step_thickness,pdf=args.pdf,strict_review=args.strict_review,caption=args.caption))
    except (OSError, ValueError, TTLibError, ezdxf.DXFError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
