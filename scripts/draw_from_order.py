"""Generate specified planar native hole groups and polygon hatches from a typed design order."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

import ezdxf
from ezdxf import zoom
from deliver import require, structured_order
from engineering_features import RULES
from features import number


def generate(source, output):
    order, rows = structured_order(source.read_bytes())
    doc = ezdxf.new("R2013", setup=True)
    doc.units = order["units"]
    m = doc.modelspace()
    requested = []
    for row in rows.values():
        require(not row.get("open_question"),
                "Unresolved source requirement " + row["id"])
        for c in row["checks"]:
            kind = c["kind"]
            require(kind in ("circle-pattern", "hatch-boundary"),
                    "Unsupported drafting recipe: " + kind)
            allowed = RULES[kind][1] | {"id", "kind"}
            require(set(c) == allowed, "Missing or extra drawing fields")
            name = c["layer"]
            require(
                isinstance(name, str) and name.strip()
                and name not in doc.layers,
                "Recipe needs a unique dedicated layer")
            doc.layers.new(name)
            if kind == "circle-pattern":
                diameter = number(c["diameter"], "diameter")
                require(diameter > 0, "Invalid diameter")
                for center in c["centers"]:
                    require(len(center) == 2, "Expected XY center")
                    m.add_circle(center,
                                 diameter / 2,
                                 dxfattribs={"layer": name})
            else:
                h = m.add_hatch(dxfattribs={"layer": name})
                if c["pattern"].upper() == "SOLID":
                    h.set_solid_fill(color=256)
                else:
                    from ezdxf.tools.pattern import ISO_PATTERN
                    require(c["pattern"].upper() in ISO_PATTERN,
                            "Unknown native pattern")
                    h.set_pattern_fill(c["pattern"].upper(), color=256)
                h.paths.add_polyline_path(c["vertices"], is_closed=True)
            requested.append(c)
    require(requested, "No geometry specified")
    zoom.extents(m)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "candidate.dxf"
        doc.saveas(stage)
        saved = ezdxf.readfile(stage)
        for rule in requested:
            status, detail = RULES[rule["kind"]][0](
                saved, rule, order["geometry_tolerance"])
            require(status == "PASS", str(detail))
        os.link(stage, output)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()
    try:
        generate(args.source, args.output)
    except (ValueError, TypeError, KeyError, IndexError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
