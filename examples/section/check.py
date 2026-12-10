"""Read back actual entities; use independent rectangles at the section plane."""
import argparse
from collections import Counter
from pathlib import Path

import ezdxf
from ezdxf.math import Vec2, is_point_in_polygon_2d
from ezdxf.path import from_hatch


def require(condition, message):
    if not condition:
        raise ValueError(message)


def segment(a, b):
    return frozenset([Vec2(a), Vec2(b)])


def check(path):
    doc = ezdxf.readfile(path)
    model = doc.modelspace()
    require(doc.units == 4, "Expected millimetres.")
    require(Counter(e.dxftype() for e in model) == {"LINE": 42, "TEXT": 1, "HATCH": 1},
            "Unexpected native entity inventory.")
    require(all(not doc.layers.get(e.dxf.layer).is_locked() for e in model),
            "Expected individually editable objects on unlocked layers.")
    hatch, = model.query("HATCH")
    require((hatch.dxf.layer, hatch.dxf.pattern_name, hatch.dxf.pattern_scale,
             hatch.dxf.pattern_angle) == ("填充", "ANSI31", 1, 0), "Wrong section hatch.")
    boundary, = hatch.paths
    outlines = list(model.query('LINE[layer=="轮廓线"]'))
    require(len(outlines) == 26 and hatch.dxf.associative and
            set(boundary.source_boundary_objects) == {e.dxf.handle for e in outlines},
            "The hatch must reference this section's outlines.")
    edges = {segment(e.start, e.end) for e in boundary.edges if e.EDGE_TYPE == "LineEdge"}
    require(len(edges) == 26 and edges == {segment(e.dxf.start, e.dxf.end) for e in outlines},
            "An editable outline no longer matches its saved hatch boundary.")
    polygon, = from_hatch(hatch)
    require(polygon.is_closed, "Open section boundary.")
    shape = [Vec2(p) for p in polygon.flattening(0.01)]
    require({min(p.x for p in shape), max(p.x for p in shape)} == {0, 173} and
            {min(p.y for p in shape), max(p.y for p in shape)} == {0, 93},
            "Wrong section extents.")
    # Independent material intervals at y=39, transcribed from plan and elevations.
    solids = [(0, 0, 173, 3), (8, 3, 173, 6), (152, 6, 157, 78),
              (16, 54, 21, 78), (81, 54, 86, 78), (0, 78, 173, 83),
              (0, 83, 5, 93), (168, 83, 173, 93)]
    for ix in range(173):
        for iz in range(93):
            x, z = ix + 0.5, iz + 0.5
            expected = any(l < x < r and b < z < t for l, b, r, t in solids)
            require((is_point_in_polygon_2d(Vec2(x, z), shape) == 1) == expected,
                    f"Wrong material or void at ({x}, {z}).")

    expected_edges = {segment((5, 93), (168, 93)), segment((0, 3), (0, 6)),
                      segment((0, 6), (8, 6))}
    expected_edges.update(segment((x, 6), (x, 54)) for x in [16, 21, 81, 86])
    for left, right in [(39, 63), (98, 140)]:
        expected_edges.update(segment((left, z), (right, z)) for z in [24, 62])
        expected_edges.update(segment((x, 24), (x, 62)) for x in [left, right])
    actual = {segment(e.dxf.start, e.dxf.end) for e in model.query('LINE[layer=="看线"]')}
    require(actual == expected_edges, "Visible jamb, roof, plinth or window edges differ.")
    underline, = model.query('LINE[layer=="图名线"]')
    require(segment(underline.dxf.start, underline.dxf.end) == segment((64.5, -22), (108.5, -22)),
            "Wrong title underline.")
    title, = model.query("TEXT")
    require((title.dxf.layer, title.dxf.style, title.dxf.height, title.dxf.text) ==
            ("文字", "工程字", 10, "2-2剖面图"), "Wrong drawing title.")
    print("173 × 93 mm. 16,089 material tests and 15 visible edges passed. Native hatch and title verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drawing", type=Path)
    check(parser.parse_args().drawing)
