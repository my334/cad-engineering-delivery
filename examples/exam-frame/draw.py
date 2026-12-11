"""Draw Q1 sheet divisions, binding borders and two editable title block inserts in millimetres."""
from pathlib import Path
import sys
import ezdxf
from ezdxf.enums import TextEntityAlignment

def draw(target):
    doc = ezdxf.new("R2013", setup=True, units=4)
    for name, color, linetype, weight in [
        ("粗实线", 7, "Continuous", 60), ("中实线", 5, "Continuous", 30),
        ("细实线", 3, "Continuous", 15), ("虚线", 2, "DASHED", 30),
        ("点划线", 1, "CENTER", 15)
    ]:
        doc.layers.new(name, dxfattribs={"color": color, "linetype": linetype, "lineweight": weight})
    doc.styles.new("工程字", dxfattribs={"font": "simsun.ttf"})
    model = doc.modelspace()

    def line(space, a, b, layer):
        space.add_line(a, b, dxfattribs={"layer": layer})

    def border(space, x, y, width, height, layer):
        space.add_lwpolyline([(x,y), (x+width,y), (x+width,y+height), (x,y+height)],
                             close=True, dxfattribs={"layer": layer})

    border(model, 0, 0, 594, 420, "细实线")
    line(model, (297,0), (297,420), "细实线")
    line(model, (297,210), (594,210), "细实线")
    # Left A3 is a landscape frame turned 90 degrees. Its binding edge is now below.
    border(model, 5, 25, 287, 390, "粗实线")
    for bottom in (5, 215):
        border(model, 322, bottom, 267, 200, "粗实线")

    block = doc.blocks.new("考试标题栏")
    border(block, 0, 0, 130, 32, "粗实线")
    lines = [((0,16),(130,16)), ((0,8),(65,8)), ((90,24),(130,24)),
             ((90,16),(90,32)), ((105,16),(105,32))]
    lines.extend(((x,0),(x,16)) for x in (15,45,65))
    for a, b in lines:
        line(block, a, b, "细实线")
    for value, x, y, height in [
        ("CAD 技能等级考试",45,24,5), ("比例",97.5,28,2.5), ("图号",97.5,20,2.5),
        ("姓名",7.5,12,2.5), ("考号",7.5,4,2.5), ("成绩",55,12,2.5),
        ("（考生所在单位）",97.5,8,3.5)
    ]:
        text = block.add_text(value, dxfattribs={"layer":"细实线", "height":height, "style":"工程字"})
        text.set_placement((x,y), align=TextEntityAlignment.MIDDLE_CENTER)
    model.add_blockref(block.name, (589-130,215))
    model.add_blockref(block.name, (292,415-130), dxfattribs={"rotation":90})
    doc.set_modelspace_vport(450, center=(297,210))
    doc.saveas(target)

if __name__ == "__main__":
    draw(Path(sys.argv[1]))
