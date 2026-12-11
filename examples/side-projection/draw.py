"""第三题。已知投影逐边重绘，W 投影用深度与标高建模。"""
import sys
import ezdxf
from ezdxf.enums import TextEntityAlignment

doc = ezdxf.new("R2010", units=4)
m = doc.modelspace()
doc.linetypes.new("DASHED", dxfattribs={"description": "short dash", "pattern": [3, 2, -1]})
for name, weight, color in [("VIEWS", 60, 7), ("HIDDEN", 30, 2), ("SECTION", 60, 7),
                            ("BEYOND", 30, 5), ("CONCRETE", 15, 3), ("CUT_MARK", 60, 7), ("LABEL", 15, 3)]:
    doc.layers.new(name, dxfattribs={"color": color, "lineweight": weight,
                                    "linetype": "DASHED" if name == "HIDDEN" else "Continuous"})

def chain(points, layer="VIEWS", offset=(0, 0)):
    coords = [(x+offset[0], y+offset[1]) for x,y in points]
    return [m.add_line(a,b,dxfattribs={"layer":layer}) for a,b in zip(coords,coords[1:])]

chain([(0,0),(106,0),(106,68),(83,68),(46,48),(38,48),(38,24),(0,24),(0,0)])
for points in [[(0,8),(53,8),(53,0)],[(0,16),(38,16)],[(38,8),(38,24)],
               [(38,32),(46,32)],[(46,8),(46,48)]]:
    chain(points)
chain([(38,24),(53,24),(53,32),(68,32),(68,40),(83,40),(83,48),(106,48)],"HIDDEN")
chain([(46,0),(46,8)],"HIDDEN")

plan=(0,-115)
for points in [[(0,0),(53,0),(53,15),(46,15)],[(0,0),(0,75),(106,75),(106,30),(46,30)],
               [(0,15),(46,15)],[(0,23),(38,23)],[(38,8),(46,8),(46,38),(38,38),(38,8)],
               [(38,30),(46,30)],[(46,38),(106,38)],[(53,38),(53,75)],[(68,38),(68,75)],
               [(83,30),(83,75)]]:
    chain(points, offset=plan)
for y,sign in [(0,-1),(75,1)]:
    chain([(14,y+5*sign),(14,y+12*sign),(20,y+12*sign)],"CUT_MARK",plan)
    m.add_text("1",dxfattribs={"height":3.5,"layer":"LABEL"}).set_placement((22,plan[1]+y+12*sign))

side=(140,0)
profile=[(0,0),(75,0),(75,24),(23,24),(23,16),(15,16),(15,8),(0,8),(0,0)]
def side_projection(points):
    return [(75-depth, height) for depth,height in points]


edges=chain(side_projection(profile),"SECTION",side)
h=m.add_hatch(dxfattribs={"layer":"CONCRETE"})
h.set_pattern_fill("AR-CONC",scale=0.10)
loop=h.paths.add_edge_path()
for edge in edges:
    loop.add_line(edge.dxf.start,edge.dxf.end)
h.associate(loop,edges)
for points in [[(8,8),(8,32),(30,32)],[(30,24),(30,68),(38,68),(38,24)],
               [(30,48),(38,48)],[(38,32),(75,32)],[(38,40),(75,40)],
               [(38,48),(75,48),(75,24)]]:
    chain(side_projection(points),"BEYOND",side)
m.add_text("1–1 剖面图",dxfattribs={"height":4,"layer":"LABEL"}).set_placement((177.5,-9),align=TextEntityAlignment.MIDDLE_CENTER)
doc.set_modelspace_vport(235,center=(108,-29))
doc.saveas(sys.argv[1])
