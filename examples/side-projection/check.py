"""Compare material slices to dimension chains from the given front and plan projections."""
import sys
import json
from pathlib import Path
from math import isclose, dist
import ezdxf
from ezdxf.path import from_hatch
from ezdxf.math import Vec2, area, is_point_in_polygon_2d

d=ezdxf.readfile(sys.argv[1])
model=d.modelspace()
h,=model.query("HATCH")
boundary,=from_hatch(h)
vertices=[Vec2(p) for p in boundary.flattening(0.01)]
assert h.dxf.pattern_name == "AR-CONC" and h.dxf.associative and boundary.is_closed
assert abs(area(vertices)-1496)<0.001
for depth in range(75):
    expected_top=8 if depth<15 else 16 if depth<23 else 24
    for height in range(69):
        point=Vec2(215-depth-0.5,height+0.5)
        assert (is_point_in_polygon_2d(point,vertices)==1)==(height<expected_top)
assert not model.query("DIMENSION")
spec = json.loads(Path(__file__).with_name("spec.json").read_text(encoding="utf-8"))
for layer_name, linetype, weight in [("VIEWS", "CONTINUOUS", 60), ("HIDDEN", "DASHED", 30)]:
    layer = d.layers.get(layer_name)
    assert layer.dxf.lineweight == weight
    assert not (layer.is_off() or layer.is_frozen()) and layer.dxf.linetype.upper() == linetype
    expected = sum(dist(rule["a"], rule["b"]) for rule in spec["requirements"]
                   if rule["kind"] == "visible_edge" and rule["layer"].casefold() == layer_name.casefold())
    edges = [edge for edge in model if edge.dxf.layer.casefold() == layer_name.casefold()]
    assert all(edge.dxftype() == "LINE" and not edge.dxf.invisible and
               edge.dxf.linetype.upper() in ("BYLAYER", linetype) for edge in edges)
    length = sum(edge.dxf.start.distance(edge.dxf.end) for edge in edges)
    assert isclose(length, expected, rel_tol=0, abs_tol=0.01), f"{layer_name} 总线长与原视图不符"
outline = list(model.query('LINE[layer=="SECTION"]'))
loop, = h.paths
assert set(loop.source_boundary_objects) == {edge.dxf.handle for edge in outline}
def segment(a, b):
    return frozenset((Vec2(a), Vec2(b)))
assert {segment(e.start, e.end) for e in loop.edges} == {segment(e.dxf.start, e.dxf.end) for e in outline}
marks = {segment(e.dxf.start, e.dxf.end) for e in model.query('LINE[layer=="CUT_MARK"]')}
assert marks == {segment((14, y), (20, y)) for y in (-127, -28)} | {
    segment((14,-127), (14,-120)), segment((14,-28), (14,-35))}
assert sorted(t.dxf.text for t in model.query('TEXT[layer=="LABEL"]')) == ["1", "1", "1–1 剖面图"]
print("已核对剖切区 1496 mm²、5175 个实料/空区采样点、关联混凝土填充及无尺寸实体。剖后可见边待独立答案复核。")
