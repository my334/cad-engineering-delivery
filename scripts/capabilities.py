"""Discover installed tools and optionally measure the bundled DXF in FreeCAD."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile


def probe():
    names = ("accoreconsole", "ODAFileConverter", "dwgwrite", "dwgread", "dwg2dxf",
             "dxf2dwg", "openscad", "solidcraft-cli")
    commands = {name: shutil.which(name) for name in names}
    commands["FreeCADCmd"] = shutil.which("FreeCADCmd") or shutil.which("freecadcmd")
    modules = {name: importlib.util.find_spec(name) is not None
               for name in ("ezdxf", "win32com", "cadquery", "omnicad")}
    dwg = any(commands[key] for key in ("accoreconsole", "ODAFileConverter", "dwgwrite", "dxf2dwg"))
    return {"platform": platform.system(), "commands": commands, "modules": modules,
            "dwg_status": "NOT_TESTED" if dwg or modules["win32com"] else "BLOCKED",
            "note": "Installed dependency alone does not prove generation or readback."}


def read_freecad_edges(command, drawing, timeout=45):
    """Import saved DXF through FreeCAD's native importer in an isolated console."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        target = root / "edges.json"
        env = {**os.environ, "XDG_CONFIG_HOME": str(root/"config"), "XDG_DATA_HOME": str(root/"data"),
               "XDG_CACHE_HOME": str(root/"cache"), "RC2_DXF": str(drawing.resolve()),
               "RC2_READINGS": str(target)}
        code = """
import Import, Part, json, os
from pathlib import Path
prefs = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
for key in ("dxfUseDraftVisGroups", "dxfCreateDraft", "dxfCreateSketch", "groupLayers"):
    prefs.SetBool(key, False)
prefs.SetBool("dxfCreatePart", True)
doc = App.newDocument("Readback")
Import.readDXF(os.environ["RC2_DXF"], doc.Name)
doc.recompute()
curves = []
for obj in doc.Objects:
    if not hasattr(obj, "Shape"):
        continue
    for edge in obj.Shape.Edges:
        c = edge.Curve
        row = {"kind": "line" if isinstance(c, Part.Line) else c.TypeId}
        u, v = edge.FirstParameter, edge.LastParameter
        start, middle, end = [edge.valueAt(t) for t in (u,(u+v)/2,v)]
        row.update(a=[start.x,start.y], b=[end.x,end.y], mid=[middle.x,middle.y],
                   z_error=max(abs(p.z) for p in (start,middle,end)))
        if isinstance(c, Part.Circle):
            row.update(kind="circle" if edge.isClosed() else "arc",
                       center=[c.Center.x, c.Center.y], radius=c.Radius,
                       sweep=(v-u)*180/3.141592653589793)
        box = edge.BoundBox
        row["bounds"] = [box.XMin, box.YMin, box.XMax, box.YMax]
        curves.append(row)
result = {"version": App.Version()[:3], "edges": curves}
Path(os.environ["RC2_READINGS"]).write_text(json.dumps(result))
"""
        p = subprocess.run([command, "-u", str(root/"user.cfg"), "-s", str(root/"system.cfg"), "-c"],
                           input=f"exec({code!r})\nexit()\n", env=env, cwd=root,
                           capture_output=True, text=True, errors="replace", timeout=timeout)
        if p.returncode or not target.exists():
            raise ValueError("FreeCAD import failed: " + (p.stderr or p.stdout)[-1200:])
        return json.loads(target.read_bytes())


def confirm_geometry(drawing, order):
    from metrology import SHAPES, nominal, compare_edges
    rules = [c for row in order["requirements"] for c in row["checks"]]
    if order["units"] != 4 or any(c["kind"] == "hatch-boundary" for c in rules):
        raise ValueError("FreeCAD comparison requires an order in mm without fills")
    command = probe()["commands"]["FreeCADCmd"]
    if not command:
        raise ValueError("FreeCAD console missing")
    expected = [e for c in rules if c["kind"] in SHAPES for e in nominal(c)]
    data = read_freecad_edges(command,drawing)
    evidence = compare_edges(expected,data["edges"],order["geometry_tolerance"]/1000)
    evidence.update(status="PASS" if evidence["passed"] else "FAIL", freecad_version=data["version"],
                    scope="all imported model edges, mm; excludes layers and dimension graphics",
                    readings=data["edges"])
    return evidence


def smoke(command):
    fixture = Path(__file__).resolve().parents[1]/"assets"/"engineering-example"
    if not command:
        return {"status": "BLOCKED", "reason": "FreeCAD console missing"}
    try:
        data = read_freecad_edges(command, fixture/"example.dxf")
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "BLOCKED", "reason": str(exc)}
    circles = sorted([*e["center"], 2*e["radius"]] for e in data["edges"] if e["kind"] == "circle")
    expected = [[7, 11, 6.4], [32, 18, 6.4], [53, 9, 6.4]]
    ok = len(circles) == 3 and all(abs(a-b) < 1e-5 for row, ref in zip(circles, expected)
                                   for a, b in zip(row, ref))
    return {"status": "PASS" if ok else "FAIL", "freecad_version": data["version"],
            "scope": "engineering-example modelspace circles (center X, center Y, diameter), mm",
            "circles": circles, "unmeasured": ["HATCH", "DWG"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-dxf", action="store_true", help="Reopen the bundled fixture and measure its three holes")
    args = parser.parse_args()
    result = probe()
    if args.smoke_dxf:
        result["fixture_readback"] = smoke(result["commands"]["FreeCADCmd"])
    print(json.dumps(result, indent=2))
    if args.smoke_dxf:
        raise SystemExit({"PASS": 0, "FAIL": 1, "BLOCKED": 2}[result["fixture_readback"]["status"]])
