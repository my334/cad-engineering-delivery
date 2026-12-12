"""Independent model-space measurements for optional per-job specifications."""
import math

from features import view_edge, visible
from engineering_features import check_pattern_definition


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
            if edge.dxf.layer.casefold() != layer.casefold() or not visible(model.doc, edge):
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
                  if e.dxf.layer.casefold() == layer.casefold() and e.dxf.text == rule["text"] and visible(model.doc, e)]
        if len(labels) != 1:
            raise ValueError(f"应有一个匹配图名，实际 {len(labels)} 个")
        align, point, _ = labels[0].get_placement()
        if align.name != rule["alignment"]:
            raise ValueError(f"文字对齐方式为 {align.name}，期望 {rule['alignment']}")
        return point.x if kind == "text_x" else point.y
    raise ValueError(f"Unsupported measurement: {kind}")


def evaluate(doc, spec, rows):
    codes = {"mm":4, "cm":5, "m":6, "in":1, "ft":2}
    unit = spec["units"]
    if spec["format"] != "reference-dxf-spec-1" or codes.get(unit) != doc.units:
        raise ValueError("Expected reference-dxf-spec-1 and matching mm, cm, m, in or ft units")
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
        if rule["kind"] == "hatch_pattern":
            matches = [h for h in doc.modelspace().query("HATCH")
                       if h.dxf.layer.casefold() == rule["layer"].casefold()]
            status, detail = "FAIL", {"count": len(matches)}
            if len(matches) == 1:
                h = matches[0]
                name = rule["pattern"].upper()
                if (h.dxf.pattern_name.upper() == name and visible(doc, h)
                        and not h.dxf.solid_fill and not h.gradient and h.pattern):
                    status, detail = check_pattern_definition(doc, h, name)
            row.update(passed=status == "PASS", status=status, detail=detail,
                       expected_pattern=rule["pattern"], message=f"{rule['label']}：{status}")
            continue
        if rule["kind"] in ("visible_edge", "absent_edge"):
            tol = number(rule["tolerance"], "tolerance")
            status, detail = view_edge(doc, {"origin": [0, 0], "x_axis": [1, 0], "layers": [rule["layer"]],
                                             "a": rule["a"], "b": rule["b"],
                                             "presence": "absent" if rule["kind"] == "absent_edge" else "required"}, tol)
            row.update(passed=status == "PASS", status=status, detail=detail, tolerance=tol,
                       expected_endpoints=[rule["a"], rule["b"]], unit=unit,
                       message=f"{rule['label']}：{status}")
            continue
        target = number(rule["expected"], "expected")
        tol = number(rule["tolerance"], "tolerance")
        if tol < 0:
            raise ValueError("Tolerance must be nonnegative")
        row.update(expected=target, tolerance=tol, unit=unit)
        try:
            actual = number(measure(doc.modelspace(), rule), "actual")
        except ValueError as exc:
            row["message"] = f"{rule['label']}：{exc}"
            continue
        delta = actual - target
        slack = 4 * max(math.ulp(actual), math.ulp(target))
        row.update(actual=actual, deviation=delta, passed=abs(delta) <= tol + slack)
        row["message"] = (f"{rule['label']}实测 {actual:g} {unit}，期望 {target:g} {unit}，"
                          f"偏移 {delta:+g} {unit}")
    failed = [r["message"] for r in rows if not r["passed"]]
    if failed:
        raise ValueError("\n".join(failed))
