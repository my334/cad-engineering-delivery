"""Construct an acute planar projected angle and read its saved native DXF dimension."""
import math
from ezdxf.math import Vec2


def add_projected_angle(layout,
                        center,
                        along,
                        base,
                        *,
                        dimstyle="Standard",
                        dxfattribs=None,
                        override=None):
    """XY projection versus horizontal, 0 < acute angle <= 90 degrees."""
    p, q = Vec2(center), Vec2(along)
    direction = q - p
    if direction.magnitude == 0 or abs(direction.y) < 1e-12:
        raise ValueError(
            "Degenerate or parallel projection; use a linear note")
    reference = Vec2(1 if direction.x >= 0 else -1, 0)
    first, second = (q, p + reference)
    if direction.det(reference) < 0:
        first, second = second, first
    dim = layout.add_angular_dim_3p(base,
                                    p,
                                    first,
                                    second,
                                    dimstyle=dimstyle,
                                    dxfattribs=dxfattribs,
                                    override=override)
    dim.render()
    expected = math.degrees(math.atan2(abs(direction.y), abs(direction.x)))
    if not math.isclose(
            dim.dimension.get_measurement(), expected, abs_tol=1e-8):
        raise ValueError("Rendered dimension selected a different angle")
    return dim.dimension
