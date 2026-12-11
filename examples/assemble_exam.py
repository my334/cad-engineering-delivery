"""Place the verified Q3 view on the upper right A4 panel of the Q1 sheet at 1:1."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

import ezdxf
from ezdxf import bbox, xref

EXAMPLES = Path(__file__).resolve().parent
sys.path.insert(0, str(EXAMPLES.parent / "scripts"))
from draft import digest, render
from run import VERSION

BLOCK_NAME = "第三题_组合体"
ORIGIN = (340, 344)


def read_result(folder, example):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    drawing = folder / "drawing.dxf"
    inputs = report["inputs_sha256"]
    if report["status"] != "passed" or digest(drawing) != report["drawing_sha256"]:
        raise ValueError(f"{example}: drawing must match its successful report")
    for filename in ("spec.json", "draw.py", "check.py", "source.md"):
        if digest(EXAMPLES / example / filename) != inputs.get(filename):
            raise ValueError(f"{example}: {filename} differs from the installed exercise")
    if digest(folder / "spec.json") != inputs["spec.json"]:
        raise ValueError(f"{example}: saved specification differs from the report")
    doc = ezdxf.readfile(drawing)
    if doc.units != 4:
        raise ValueError(f"{example}: expected millimetres")
    return doc, report


def verify_placement(doc, source):
    ref, = [e for e in doc.modelspace().query("INSERT") if e.dxf.name == BLOCK_NAME]
    if (tuple(ref.dxf.insert) != (*ORIGIN, 0) or ref.dxf.rotation or
            (ref.dxf.xscale, ref.dxf.yscale, ref.dxf.zscale) != (1, 1, 1)):
        raise ValueError("Expected a 1:1 translation")
    block = doc.blocks[BLOCK_NAME]
    if Counter(e.dxftype() for e in block) != Counter(e.dxftype() for e in source.modelspace()):
        raise ValueError("The copied view has a different entity inventory")
    hatch, = block.query("HATCH")
    loop, = hatch.paths
    edges = {e.dxf.handle for e in block.query('LINE[layer=="SECTION"]')}
    if not hatch.dxf.associative or len(edges) != 8 or set(loop.source_boundary_objects) != edges:
        raise ValueError("The section hatch lost its boundary links")
    for entity in ref.virtual_entities():
        box = bbox.extents([entity])
        if not box.has_data:
            raise ValueError("Could not measure an entity in the placed drawing")
        low, high = box.extmin, box.extmax
        if low.x < 322 or low.y < 215 or high.x > 589 or high.y > 415:
            raise ValueError("View exceeds the upper A4 frame")
        if high.x >= 459 and low.y <= 247:
            raise ValueError("View overlaps the title block")
    return {"insert_mm": list(ORIGIN), "scale": 1, "section_boundary_links": len(edges),
            "a4_inner_bounds_mm": [322, 215, 589, 415], "title_clear": True}


def assemble(frame_dir, view_dir, output):
    if output.exists() or output.is_symlink():
        raise FileExistsError("Choose a new output directory")
    frame, frame_report = read_result(frame_dir, "exam-frame")
    view, view_report = read_result(view_dir, "side-projection")
    reports = (frame_report, view_report)
    spec = json.loads((EXAMPLES / "side-projection/spec.json").read_text(encoding="utf-8"))
    pin = spec["reference"]["declared_sha256"]
    reference = {"declared_sha256": pin}
    if all(r["reference"].get("verified_sha256") == pin and
           r["inputs_sha256"].get(r["reference"].get("file")) == pin for r in reports):
        reference["verified_sha256"] = pin

    block = frame.blocks.new(BLOCK_NAME)
    loader = xref.Loader(view, frame, conflict_policy=xref.ConflictPolicy.NUM_PREFIX)
    loader.load_modelspace(target_layout=block)
    loader.execute()
    frame.modelspace().add_blockref(BLOCK_NAME, ORIGIN)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "sheet"
        stage.mkdir()
        drawing = stage / "drawing.dxf"
        frame.saveas(drawing)
        saved = ezdxf.readfile(drawing)
        placement = verify_placement(saved, view)
        audit = saved.audit()
        if audit.fixes or audit.errors:
            raise ValueError("Assembled DXF needs repair")
        preview = stage / "preview.png"
        fonts = Path(tmp) / "fonts"
        fonts.mkdir()
        faces = render(saved, preview, {}, fonts)
        pending = list(dict.fromkeys(note for report in reports for note in report["pending_review"]))
        report = {
            "version": VERSION, "status": "passed", "engineering_release": False,
            "scope": "第一题图框和第三题剖视图，第二、四题的图位留空",
            "reference": reference, "placement": placement, "pending_review": pending,
            "review_status": "REVIEW_REQUIRED" if pending else "DECLARED_CHECKS_PASSED",
            "inputs_sha256": {"frame.dxf": frame_report["drawing_sha256"],
                              "section.dxf": view_report["drawing_sha256"]},
            "drawing_sha256": digest(drawing), "preview_sha256": digest(preview), "preview_fonts": faces,
        }
        (stage / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frame", type=Path, help="exam-frame result directory")
    parser.add_argument("view", type=Path, help="side-projection result directory")
    parser.add_argument("output", type=Path, help="new assembled result directory")
    args = parser.parse_args()
    try:
        assemble(args.frame, args.view, args.output)
    except (ValueError, OSError, KeyError, ezdxf.DXFError) as exc:
        parser.exit(1, f"{exc}\n")
