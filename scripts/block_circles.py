"""Measure placed circle instances in WCS, preserving layer-0 inheritance."""
from collections import defaultdict

from ezdxf.math import Matrix44, NonUniformScalingError
from ezdxf.xclip import XClip


def placed_circles(doc, inserts, targets, tol):
    readings = defaultdict(list)
    pending = defaultdict(set)

    def layer_visible(name):
        layer = doc.layers.get(name)
        return not (layer.is_off() or layer.is_frozen())

    def walk(ref, inherited, matrix, parents, path, parent_visible):
        name = ref.dxf.name
        key = name.casefold()
        block = doc.blocks.get(name)
        if (block is None or block.block.is_xref or block.block.is_xref_overlay
                or key in parents or key.startswith("*u")
                or (ref.has_extension_dict and XClip(ref).has_clipping_path and XClip(ref).is_clipping_enabled)):
            pending[None].add(name)
            return
        for attrib in ref.attribs:
            layer = attrib.dxf.layer.casefold()
            layer = inherited if layer == "0" else layer
            if layer in targets:
                pending[layer].add(name)
        vis = parent_visible and layer_visible(inherited) and not ref.dxf.invisible
        if (ref.dxf.row_count > 1 and not ref.dxf.row_spacing
                or ref.dxf.column_count > 1 and not ref.dxf.column_spacing):
            pending[None].add(name)
            return
        placements = ref.multi_insert() if ref.mcount > 1 else (ref,)
        for n, placement in enumerate(placements):
            world = placement.matrix44() @ matrix
            steps = path + [(ref.dxf.handle, n)]
            for e in block:
                layer = e.dxf.layer.casefold()
                if layer == "0":
                    layer = inherited
                if e.dxftype() == "INSERT":
                    walk(e, layer, world, parents | {key}, steps, vis)
                    continue
                if layer not in targets:
                    continue
                if e.dxftype() != "CIRCLE" or e.dxf.thickness:
                    pending[layer].add(name)
                    continue
                copy = e.copy()
                try:
                    copy.transform(world)
                except NonUniformScalingError:
                    pending[layer].add(name)
                    continue
                normal = copy.dxf.extrusion.normalize()
                center = copy.ocs().to_wcs(copy.dxf.center)
                if max(abs(normal.x), abs(normal.y)) > 1e-12 or abs(center.z) > tol:
                    pending[layer].add(name)
                    continue
                readings[layer].append(dict(handle=e.dxf.handle, insert_path=steps,
                    center=[center.x, center.y], diameter=2 * copy.dxf.radius,
                    visible=bool(vis and layer_visible(layer) and not e.dxf.invisible)))

    for ref in inserts:
        walk(ref, ref.dxf.layer.casefold(), Matrix44(), set(), [], True)
    return readings, pending
