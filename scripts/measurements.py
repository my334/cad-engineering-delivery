"""Independent model-space measurements for optional per-job specifications."""
import math


def number(value, name):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"Expected finite number for {name}")
    return value


def measure(model, rule):
    layer = rule["layer"]
    kind = rule["kind"]
    if kind in {"section_width", "section_left"}:
        # Intersect native outline lines with a horizontal probe in this X window.
        y = number(rule["y"], "probe y")
        lo, hi = (number(x, "probe x") for x in rule["x_window"])
        xs = []
        for edge in model.query("LINE"):
            if edge.dxf.layer != layer:
                continue
            a, b = edge.dxf.start, edge.dxf.end
            if min(a.y, b.y) <= y < max(a.y, b.y):
                x = a.x + (y - a.y) * (b.x - a.x) / (b.y - a.y)
                if lo <= x <= hi:
                    xs.append(x)
        if len(xs) != 2:
            raise ValueError(f"截线应与两条边相交，实际 {len(xs)} 条")
        return max(xs) - min(xs) if kind == "section_width" else min(xs)
    if kind in {"text_x", "text_y"}:
        labels = [e for e in model.query("TEXT")
                  if e.dxf.layer == layer and e.dxf.text == rule["text"]]
        if len(labels) != 1:
            raise ValueError(f"应有一个匹配图名，实际 {len(labels)} 个")
        align, point, _ = labels[0].get_placement()
        if align.name != rule["alignment"]:
            raise ValueError(f"文字对齐方式为 {align.name}，期望 {rule['alignment']}")
        return point.x if kind == "text_x" else point.y
    raise ValueError(f"Unsupported measurement: {kind}")


def evaluate(doc, spec, rows):
    if spec["format"] != "reference-dxf-spec-1" or spec["units"] != "mm" or doc.units != 4:
        raise ValueError("Expected reference-dxf-spec-1 and millimetres in spec and DXF")
    if not spec["requirements"]:
        raise ValueError("Empty requirements")
    ids = set()
    for rule in spec["requirements"]:
        key = rule["id"]
        if not key or key in ids or not rule["locator"] or rule["basis"] not in {
            "explicit", "derived", "estimated", "unresolved"
        }:
            raise ValueError(f"Invalid requirement {key}")
        ids.add(key)
        row = {k: rule[k] for k in ("id", "label", "locator", "basis")}
        rows.append(row)
        row["passed"] = False
        if rule["basis"] == "unresolved":
            row["message"] = f"{rule['label']}：待核实"
            continue
        target = number(rule["expected"], "expected")
        tol = number(rule["tolerance"], "tolerance")
        if tol < 0:
            raise ValueError("Tolerance must be nonnegative")
        row.update(expected=target, tolerance=tol, unit="mm")
        try:
            actual = number(measure(doc.modelspace(), rule), "actual")
        except ValueError as exc:
            row["message"] = f"{rule['label']}：{exc}"
            continue
        delta = actual - target
        slack = 4 * max(math.ulp(actual), math.ulp(target))
        row.update(actual=actual, deviation=delta, passed=abs(delta) <= tol + slack)
        row["message"] = (f"{rule['label']}实测 {actual:g} mm，期望 {target:g} mm，"
                          f"偏移 {delta:+g} mm")
    failed = [r["message"] for r in rows if not r["passed"]]
    if failed:
        raise ValueError("\n".join(failed))
