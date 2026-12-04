"""Scope native feature checks to dedicated modelspace layers and placed blocks."""
from collections import defaultdict


def isolated_layer(doc, name, kind, by_layer=None):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing dedicated layer")
    key = name.casefold()
    entities = (by_layer.get(key, ()) if by_layer is not None else
                [e for e in doc.modelspace() if e.dxf.layer.casefold() == key])
    unsupported = sorted(
        {e.dxftype()
         for e in entities if e.dxftype() != kind})
    if unsupported:
        return [], ("NOT_TESTED", {
            "layer": name,
            "unsupported_entities": unsupported
        })
    return entities, None


def inserted_layers(doc, inserts):
    """Index effective layers in placed blocks, without approximating transformed geometry."""
    pending = [(e.dxf.name, e.dxf.layer.casefold()) for e in inserts]
    visited = set()
    layers = defaultdict(set)
    while pending:
        name, inherited = pending.pop()
        key = (name.casefold(), inherited)
        if key in visited:
            continue
        visited.add(key)
        block = doc.blocks.get(name)
        if block is None or block.block.is_xref or block.block.is_xref_overlay:
            layers[None].add(name)  # External or unresolved contents may affect any layer.
            continue
        for entity in block:
            layer = entity.dxf.layer.casefold()
            if layer == "0":
                layer = inherited
            if entity.dxftype() == "INSERT":
                pending.append((entity.dxf.name, layer))
            else:
                layers[layer].add(name)
    return layers


def layer_result(doc, layer, passed, detail, indirect):
    if not passed:
        return "FAIL", detail
    if indirect is None:
        indirect = inserted_layers(doc, doc.modelspace().query("INSERT"))
    names = indirect.get(layer.casefold(), set()) | indirect.get(None, set())
    if names:
        return "NOT_TESTED", {**detail, "unmeasured_blocks": sorted(names),
                              "reason": "Placed block geometry may affect this dedicated layer"}
    return "PASS", detail


def same_loop(a, b, tol):
    if len(a) != len(b):
        return False
    for seq in (b, list(reversed(b))):
        for i, first in enumerate(seq):
            if a[0].distance(first) <= tol and all(
                    p.distance(seq[(i + k) % len(seq)]) <= tol
                    for k, p in enumerate(a)):
                return True
    return False
