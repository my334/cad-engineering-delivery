"""Compare material slices to dimension chains from the given front and plan projections."""
import sys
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
print("已核对剖切区 1496 mm²、5175 个实料/空区采样点、关联混凝土填充及无尺寸实体。剖后可见边待独立答案复核。")
