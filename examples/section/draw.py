"""Build the 2–2 model-space section from the three reference views."""
import argparse
from pathlib import Path

import ezdxf
from ezdxf import units
from ezdxf.enums import TextEntityAlignment


def draw(output):
    doc = ezdxf.new("R2010", units=units.MM)
    doc.header["$MEASUREMENT"] = 1
    doc.header["$LWDISPLAY"] = True
    model = doc.modelspace()
    weights = {"轮廓线": 50, "看线": 25, "填充": 18, "文字": 25, "图名线": 35}
    for layer, weight in weights.items():
        doc.layers.new(layer, dxfattribs={"color": 7, "lineweight": weight})
    doc.styles.new("工程字", dxfattribs={"font": "simfang.ttf", "width": 0.8})

    def line(start, end, layer):
        return model.add_line(start, end, dxfattribs={"layer": layer})

    # One loop runs through the roof, cut walls and plinth, including the two openings.
    outline = [
        (0, 0), (173, 0), (173, 6), (157, 6), (157, 78), (173, 78),
        (173, 93), (168, 93), (168, 83), (5, 83), (5, 93), (0, 93),
        (0, 78), (16, 78), (16, 54), (21, 54), (21, 78), (81, 78),
        (81, 54), (86, 54), (86, 78), (152, 78), (152, 6), (8, 6),
        (8, 3), (0, 3),
    ]
    hatch = model.add_hatch(dxfattribs={"layer": "填充"})
    hatch.set_pattern_fill("ANSI31", angle=0, scale=1)
    loop = hatch.paths.add_edge_path()
    edges = []
    for start, end in zip(outline, outline[1:] + outline[:1]):
        loop.add_line(start, end)
        edges.append(line(start, end, "轮廓线"))
    hatch.associate(loop, edges)

    for start, end in [((5, 93), (168, 93)), ((0, 3), (0, 6)), ((0, 6), (8, 6))]:
        line(start, end, "看线")
    for x in [16, 21, 81, 86]:
        line((x, 6), (x, 54), "看线")
    for left, right in [(39, 63), (98, 140)]:
        window = [(left, 24), (right, 24), (right, 62), (left, 62)]
        for start, end in zip(window, window[1:] + window[:1]):
            line(start, end, "看线")

    title = model.add_text("2-2剖面图", dxfattribs={
        "height": 10, "width": 0.8, "layer": "文字", "style": "工程字",
    })
    title.set_placement((86.5, -15), align=TextEntityAlignment.MIDDLE_CENTER)
    line((64.5, -22), (108.5, -22), "图名线")
    doc.set_modelspace_vport(140, center=(86.5, 34))
    doc.saveas(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    draw(parser.parse_args().output)
