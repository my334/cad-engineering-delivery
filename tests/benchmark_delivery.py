"""Compare two checkouts on the same saved DXF, frozen order and bindings."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import ezdxf


def fixture(folder, root, holes, vertices):
    from_order = {"format": "cad-order-1", "units": 4, "geometry_tolerance": 1e-5}
    doc = ezdxf.new("R2013")
    doc.units = 4
    model = doc.modelspace()
    rules = []
    if holes:
        centers = [[(i % 100) * 10, (i // 100) * 10] for i in range(holes)]
        doc.layers.new("BORES")
        for center in centers:
            model.add_circle(center, 2, dxfattribs={"layer": "BORES"})
        rules.append(dict(id="holes", kind="circle-pattern", layer="BORES",
                          diameter=4, centers=centers))
    if vertices:
        contour = [[1e5 * f(i * math.tau / vertices) for f in (math.cos, math.sin)]
                   for i in range(vertices)]
        doc.layers.new("FILL")
        model.add_lwpolyline(contour, close=True)
        model.add_hatch(dxfattribs={"layer": "FILL"}).paths.add_polyline_path(contour, is_closed=True)
        rules.append(dict(id="fill", kind="hatch-boundary", layer="FILL",
                          pattern="SOLID", vertices=contour))
    from_order["requirements"] = [
        dict(id=c["id"], statement=c["kind"], locator=c["layer"], checks=[c]) for c in rules
    ]
    source = folder / "order.json"
    source.write_text(json.dumps(from_order), encoding="utf-8")
    doc.saveas(folder / "part.dxf")
    for kind in ("baseline", "bindings"):
        subprocess.run([sys.executable, str(root / "scripts/prepare_order.py"),
                        "--source", str(source), "--emit", kind, "--output",
                        str(folder / (kind + ".json"))], check=True, capture_output=True)
    return hashlib.sha256((folder / "baseline.json").read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkouts", type=Path, nargs="+")
    p.add_argument("--holes", type=int, default=0)
    p.add_argument("--vertices", type=int, default=3000)
    p.add_argument("--runs", type=int, default=3)
    args = p.parse_args()
    if args.runs < 1 or args.holes < 0 or args.vertices < 0 or args.vertices in (1, 2) or not (args.holes or args.vertices):
        p.error("Use positive runs and at least one hole or a polygon with three or more vertices")
    roots = [r.resolve() for r in args.checkouts]
    samples = [[] for _ in roots]
    with TemporaryDirectory() as td:
        folder = Path(td)
        pin = fixture(folder, roots[0], args.holes, args.vertices)
        reference = None
        for trial in range(args.runs):
            for i in (range(len(roots)) if trial % 2 == 0 else reversed(range(len(roots)))):
                out = folder / f"result-{trial}-{i}.json"
                cmd = [sys.executable, str(roots[i] / "scripts/deliver.py"), "--source", "order.json",
                       "--baseline", "baseline.json", "--bindings", "bindings.json",
                       "--baseline-sha256", pin, "--output", str(out), "--timeout", "1800", "part.dxf"]
                start = perf_counter()
                subprocess.run(cmd, cwd=folder, check=True, capture_output=True)
                samples[i].append(perf_counter() - start)
                report = json.loads(out.read_bytes())
                if report["status"] != "BASELINE_CHECKS_PASSED":
                    raise ValueError(report["status"])
                report.pop("version")
                if reference is None:
                    reference = report
                elif reference != report:
                    raise ValueError("Evidence differs between runs or checkouts")
                print(f"{roots[i].name} round {trial + 1}: {samples[i][-1]:.4f}s", flush=True)
    times = [median(s) for s in samples]
    for root, seconds in zip(roots, times):
        print(f"{root}: median {seconds:.4f}s, baseline/current {times[0] / seconds:.2f}x")


if __name__ == "__main__":
    main()
