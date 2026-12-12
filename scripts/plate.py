"""Create or measure the XY top profile of a rectangular two-hole plate."""
import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
from string import Template

from run import read_config
from service_job import number


@dataclass(frozen=True)
class Plate:
    length: float
    width: float
    thickness: float
    spacing: float
    hole_diameter: float

    @classmethod
    def read(cls, path):
        data, _ = read_config(path)
        if not isinstance(data, dict) or data.pop("units", None) != "mm" or set(data) != set(cls.__annotations__):
            raise ValueError("Specify units=mm and exactly length, width, thickness, spacing, hole_diameter")
        if any(number(v, k) <= 0 for k, v in data.items()):
            raise ValueError("All five dimensions must be positive finite numbers")
        plate = cls(**data)
        if (plate.spacing <= plate.hole_diameter or
                plate.spacing + plate.hole_diameter >= plate.length or
                plate.hole_diameter >= plate.width):
            raise ValueError("The holes must remain separate and inside the plate")
        return plate

    def corners(self):
        x, y = self.length / 2, self.width / 2
        return [(-x, -y), (x, -y), (x, y), (-x, y)]

    def centers(self):
        return [(-self.spacing / 2, 0), (self.spacing / 2, 0)]


def draw(p, stream):
    import ezdxf
    doc = ezdxf.new("R2010")
    doc.units = 4
    doc.layers.new("OUTLINE")
    doc.layers.new("HOLES")
    model = doc.modelspace()
    model.add_lwpolyline(p.corners(), close=True, dxfattribs={"layer": "OUTLINE"})
    for xy in p.centers():
        model.add_circle(xy, p.hole_diameter / 2, dxfattribs={"layer": "HOLES"})
    doc.write(stream)


def commands(p):
    def command(operation_name, **params):
        return {"command": operation_name, "params": params}

    steps = [command("parameters.change", name=k, expression=f"{v} mm")
             for k, v in vars(p).items()]
    steps.append(command("solid.box", length="length", width="width", height="thickness",
                         corner=["-length/2", "-width/2", 0], operation="new", body_name="Plate"))
    for x in ["-spacing/2", "spacing/2"]:
        steps.append(command("solid.cylinder", radius="hole_diameter/2", height="thickness",
                             base=[x, 0, 0], axis="Z", operation="cut", targets=["Plate"]))
    return {"commands": steps}


def write_source(plate, mode, stream):
    extension = "py" if mode == "cadquery" else "scad"
    assets = Path(__file__).resolve().parent.parent / "assets"
    template = (assets / f"two-hole-plate.{extension}.tmpl").read_text(encoding="utf-8")
    stream.write(Template(template).substitute(vars(plate)))


def check(p, path, tol):
    import ezdxf
    if not math.isfinite(tol) or tol <= 0:
        raise ValueError("Tolerance must be finite and positive")
    doc = ezdxf.readfile(path)
    from features import visible
    entities = list(doc.modelspace())
    outlines = [e for e in entities if e.dxftype() == "LWPOLYLINE" and e.dxf.layer.casefold() == "outline"]
    holes = [e for e in entities if e.dxftype() == "CIRCLE" and e.dxf.layer.casefold() == "holes"]
    if doc.units != 4 or len(entities) != 3 or len(outlines) != 1 or len(holes) != 2:
        raise ValueError("Expected a millimetre profile with one outline and two circles")
    if any(not visible(doc, e) for e in entities):
        raise ValueError("Plate outline or hole is hidden")
    outline = outlines[0]
    points = list(outline.get_points("xyb"))
    if (not outline.closed or len(points) != 4 or abs(outline.dxf.elevation) > tol or
            outline.dxf.const_width or any(a or b for a,b in outline.get_points("se")) or
            any(e.dxf.thickness for e in entities) or
            any(not math.isfinite(v) for e in holes for v in (*e.dxf.center, e.dxf.radius)) or
            any(b != 0 for x, y, b in points) or
            any(tuple(e.dxf.extrusion) != (0, 0, 1) for e in entities)):
        raise ValueError("Expected a closed four-sided straight outline and XY plane entities")
    actual = [(x, y) for x, y, _ in points]
    expected = p.corners()
    if not any(all(math.dist(a, b) <= tol for a, b in zip(actual, ring[i:] + ring[:i]))
               for ring in (expected, expected[::-1]) for i in range(4)):
        raise ValueError(f"Outline mismatch: {actual}")
    holes.sort(key=lambda e: e.dxf.center.x)
    readings = []
    for h, (x, y) in zip(holes, p.centers()):
        center = tuple(h.dxf.center)
        diameter = 2 * h.dxf.radius
        if math.dist(center, (x, y, 0)) > tol or abs(diameter - p.hole_diameter) > tol:
            raise ValueError(f"Hole mismatch: center={center}, diameter={diameter}")
        readings.append({"center": center, "diameter": diameter})
    xs, ys = zip(*actual)
    measured = {"length": max(xs)-min(xs), "width": max(ys)-min(ys),
                "spacing": holes[0].dxf.center.distance(holes[1].dxf.center)}
    for name, actual_size in measured.items():
        expected_size = getattr(p, name)
        if abs(actual_size-expected_size) > tol + 4*math.ulp(expected_size):
            raise ValueError(f"{name}: expected {expected_size:g} ± {tol:g} mm, measured {actual_size:g} mm")
    return {"units": "mm", **measured, "holes": readings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["dxf", "commands", "cadquery", "openscad", "check"])
    parser.add_argument("spec", type=Path)
    parser.add_argument("file", type=Path)
    parser.add_argument("--tolerance", type=float, default=1e-6, help="DXF numerical comparison in mm")
    args = parser.parse_args()
    try:
        p = Plate.read(args.spec)
        if args.mode == "dxf" and args.file.suffix.lower() != ".dxf":
            raise ValueError("DXF output requires the .dxf extension")
        if args.mode == "check":
            print(json.dumps(check(p, args.file, args.tolerance), ensure_ascii=False))
        else:
            with args.file.open("x", encoding="utf-8") as stream:
                try:
                    if args.mode == "dxf":
                        draw(p, stream)
                    elif args.mode in ("cadquery", "openscad"):
                        write_source(p, args.mode, stream)
                    else:
                        json.dump(commands(p), stream, indent=2)
                        stream.write("\n")
                except Exception:
                    stream.close()
                    args.file.unlink(missing_ok=True)
                    raise
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
