"""Screen direct XY annotation envelopes for interference. This is a layout warning."""
from ezdxf.disassemble import make_primitive
from ezdxf.math import Vec2
from features import visible


def intersects(first, second):
    # Separating axes of both oriented rectangles, also valid for a segment.
    for points in (first,second):
        for a,b in zip(points,points[1:]+points[:1]):
            normal = (b-a).orthogonal()
            if not normal.magnitude:
                continue
            p = [normal.dot(v-a) for v in first]
            q = [normal.dot(v-a) for v in second]
            if max(p)<=min(q) or max(q)<=min(p):
                return False
    return True


def review_annotations(doc):
    labels, lines, uncertain = [], [], []
    for entity in doc.modelspace():
        if not visible(doc,entity):
            continue
        owner = entity.dxf.handle
        kind = entity.dxftype()
        if kind not in ("TEXT","MTEXT","DIMENSION","LINE","LWPOLYLINE"):
            continue
        children = entity.virtual_entities() if kind in ("DIMENSION","LWPOLYLINE") else [entity]
        for e in children:
            if not visible(doc,e,entity.dxf.layer):
                continue
            if e.dxftype()=="LINE":
                lines.append((owner,[Vec2(e.dxf.start), Vec2(e.dxf.end)]))
            if e.dxftype() in ("TEXT","MTEXT") and e.plain_text().strip():
                try:
                    points = [Vec2(p) for p in make_primitive(e).vertices()]
                except (ValueError, ArithmeticError, OSError, AttributeError):
                    points = []
                if len(points)==5 and points[0] == points[-1]:
                    labels.append((owner,points[:-1]))
                else:
                    uncertain.append(owner)
    issues = []
    if labels:
        # Intersect candidate X intervals before testing actual oriented rectangles.
        boxes = sorted((min(p.x for p in points),max(p.x for p in points),i,handle,points)
                       for i,(handle,points) in enumerate(labels+lines))
        active = []
        for left,right,i,handle,points in boxes:
            active = [v for v in active if v[0]>left]
            for _,j,other,polygon in active:
                if i>=len(labels) and j>=len(labels):
                    continue
                if handle!=other and intersects(points,polygon):
                    issues.append(dict(handles=[handle,other],
                                       kind="text/text" if max(i,j)<len(labels) else "text/line"))
            active.append((right,i,handle,points))
    return dict(status="REVIEW_REQUIRED" if issues or uncertain else "NO_CONFLICT_DETECTED",
                labels=len(labels), line_segments=len(lines), unmeasured_labels=uncertain,
                possible_overlaps=issues,
                scope="direct XY text and dimension envelopes vs other labels and straight segments; "
                      "excludes arcs, fills, block content, font substitution and other sheets")
