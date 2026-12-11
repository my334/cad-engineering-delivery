"""Read the final model and the two placed title grids independently of the draw script."""
import sys
from collections import Counter
import ezdxf
from ezdxf.math import Vec2

def bounds(poly):
    points = list(poly.vertices_in_wcs())
    assert poly.closed and len(points) == 4
    xs = [round(p.x, 6) for p in points]
    ys = [round(p.y, 6) for p in points]
    box = (min(xs), min(ys), max(xs), max(ys))
    a,b,c,d = box
    assert set(zip(xs,ys)) == {(a,b),(a,d),(c,b),(c,d)}
    return box

def ends(a, b):
    return frozenset((Vec2(a), Vec2(b)))

def check(path):
    doc = ezdxf.readfile(path)
    model = doc.modelspace()
    assert doc.units == 4
    assert Counter(e.dxftype() for e in model) == {"LWPOLYLINE":4, "LINE":2, "INSERT":2}
    frame, = model.query('LWPOLYLINE[layer=="细实线"]')
    assert bounds(frame) == (0,0,594,420)
    assert {bounds(e) for e in model.query('LWPOLYLINE[layer=="粗实线"]')} == {
        (5,25,292,415), (322,5,589,205), (322,215,589,415)}
    assert {ends(e.dxf.start, e.dxf.end) for e in model.query("LINE")} == {
        ends((297,0), (297,420)), ends((297,210), (594,210))}
    for name, color, style, width in (("粗实线",7,"CONTINUOUS",60),("中实线",5,"CONTINUOUS",30),
            ("细实线",3,"CONTINUOUS",15),("虚线",2,"DASHED",30),("点划线",1,"CENTER",15)):
        layer = doc.layers.get(name)
        assert (layer.color, layer.dxf.linetype.upper(), layer.dxf.lineweight) == (color, style, width)
    placed = set()
    for ref in model.query("INSERT"):
        assert ref.dxf.name == "考试标题栏"
        frame, = (e for e in ref.virtual_entities() if e.dxftype() == "LWPOLYLINE")
        placed.add(bounds(frame))
    assert placed == {(459,215,589,247),(260,285,292,415)}
    block = doc.blocks["考试标题栏"]
    expected = {ends((0,16),(130,16)), ends((0,8),(65,8)), ends((90,24),(130,24))}
    for x in (90,105):
        expected.add(ends((x,16),(x,32)))
    for x in (15,45,65):
        expected.add(ends((x,0),(x,16)))
    assert len(block.query("LINE")) == len(expected)
    assert {ends(e.dxf.start,e.dxf.end) for e in block.query("LINE")} == expected
    cells = {"CAD 技能等级考试": (0,16,90,32), "比例": (90,24,105,32), "图号": (90,16,105,24),
             "姓名": (0,8,15,16), "考号": (0,0,15,8), "成绩": (45,8,65,16), "（考生所在单位）": (65,0,130,16)}
    texts = block.query("TEXT")
    assert Counter(e.dxf.text for e in texts) == Counter(cells.keys())
    for e in texts:
        x1,y1,x2,y2 = cells[e.dxf.text]
        align, p, _ = e.get_placement()
        assert e.dxf.style == "工程字" and align.name == "MIDDLE_CENTER" and x1 < p.x < x2 and y1 < p.y < y2
    print("A2 594 × 420 mm；左 A3、右侧两 A4；两个 130 × 32 mm 标题栏及文字分格通过；右下 A4 无标题栏。")

if __name__ == "__main__":
    check(sys.argv[1])
