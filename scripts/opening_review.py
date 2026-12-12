"""Compare saved DXF opening-centre markers with an independently pinned raster register."""
from bisect import bisect_left, bisect_right
from collections import deque
import hashlib
import math

from PIL import Image

from block_circles import placed_circles
from calibration import calibrate, unproject
from features import visible
from run import read_config
from service_job import number


def pair(value, name):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{name} requires two coordinates")
    return [number(n, name) for n in value]


def label(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing {name}")
    return value.strip()


def fields(obj, required, name):
    if not isinstance(obj, dict) or set(obj) != set(required.split()):
        raise ValueError(f"{name} requires exactly these fields: {required}")


def read_register(path, pin, image):
    register, digest = read_config(path)
    if digest != pin.lower():
        raise ValueError("Opening register SHA-256 mismatch")
    fields_common = "format image_sha256 sheet units tolerance_px layers openings pending_review "
    if not isinstance(register,dict) or register.get("format") not in ("opening-register-1","opening-register-2"):
        raise ValueError("Unsupported opening register format")
    calibrated = register["format"] == "opening-register-2"
    fields(register,fields_common+("controls limit_px" if calibrated else "origin units_per_pixel"),"opening register")
    with image.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != register["image_sha256"]:
            raise ValueError("Opening source image SHA-256 mismatch")
        stream.seek(0)
        with Image.open(stream) as source:
            if source.format != "PNG" or getattr(source, "n_frames", 1) != 1:
                raise ValueError("Opening source must be one PNG page")
            size = source.size
            source.verify()
    label(register["sheet"], "sheet locator")
    if calibrated:
        registration = calibrate(register["controls"],register["limit_px"])
        for row in registration["controls"]:
            x,y = row["pixel"]
            if not (0<=x<size[0] and 0<=y<size[1]):
                raise ValueError("Calibration control outside image")
        register.update(calibration=registration, origin=registration["origin"],
                        units_per_pixel=registration["units_per_pixel"])
    pair(register["origin"], "origin")
    if type(register["units"]) != int or not 0 <= register["units"] <= 24:
        raise ValueError("units must be a DXF $INSUNITS code")
    for key in ("units_per_pixel", "tolerance_px"):
        if number(register[key], key) <= 0:
            raise ValueError(f"{key} must be positive")
    fields(register["layers"], "door window", "layers")
    layers = [label(v, "marker layer").casefold() for v in register["layers"].values()]
    if len(set(layers)) != 2 or "0" in layers or any(v != v.strip() for v in register["layers"].values()):
        raise ValueError("Use two distinct dedicated marker layers")
    if not isinstance(register["pending_review"], list):
        raise ValueError("pending_review must be a list")
    for note in register["pending_review"]:
        label(note, "review note")
    if not isinstance(register["openings"], list) or not register["openings"]:
        raise ValueError("Register at least one opening")
    ids = set()
    locations = set()
    for item in register["openings"]:
        fields(item, "id kind pixel", "opening")
        identifier = label(item["id"], "opening ID")
        if identifier in ids or item["kind"] not in register["layers"]:
            raise ValueError(f"{identifier}: duplicate ID or unknown opening kind")
        x, y = pair(item["pixel"], "pixel")
        if not (0 <= x < size[0] and 0 <= y < size[1]) or (x, y) in locations:
            raise ValueError(f"{identifier}: out-of-image or duplicate opening centre")
        ids.add(identifier)
        locations.add((x, y))
    return register


def marker_entities(doc, layers):
    targets = {v.casefold() for v in layers.values()}
    # Marker geometry lies in modelspace XY, regardless of the raster matching tolerance.
    readings, unsupported = placed_circles(doc, doc.modelspace().query("INSERT"), targets, 1e-8)
    for e in doc.modelspace():
        layer = e.dxf.layer.casefold()
        if layer not in targets or e.dxftype() == "INSERT":
            continue
        if e.dxftype() == "CIRCLE":
            center = e.ocs().to_wcs(e.dxf.center)
            normal = e.dxf.extrusion.normalize()
            if (max(abs(normal.x), abs(normal.y)) <= 1e-12 and abs(center.z) <= 1e-8
                    and not e.dxf.thickness and e.dxf.radius > 0):
                readings[layer].append(dict(handle=e.dxf.handle, center=[center.x, center.y],
                                            visible=visible(doc, e)))
                continue
        unsupported[layer].add(f"{e.dxftype()} #{e.dxf.handle}")
    return readings, unsupported


def match_points(expected, actual, tolerance):
    """Maximum one-to-one matching. A nearby marker can be reassigned to a second opening."""
    by_x = sorted((marker["pixel"][0], j) for j, marker in enumerate(actual) if marker["visible"])
    xs = [x for x, _ in by_x]
    neighbors = []
    for item in expected:
        x, _ = item["pixel"]
        left, right = bisect_left(xs, x - tolerance), bisect_right(xs, x + tolerance)
        candidates = [(math.dist(item["pixel"], actual[j]["pixel"]), j) for _, j in by_x[left:right]]
        neighbors.append([j for distance, j in sorted(candidates) if distance <= tolerance])
    assigned = {}
    owner = {}
    for start in range(len(expected)):
        queue = deque([start])
        visited = {start}
        previous = {}
        free = None
        while queue and free is None:
            i = queue.popleft()
            for j in neighbors[i]:
                if j in previous:
                    continue
                previous[j] = i
                if j not in owner:
                    free = j
                    break
                if owner[j] not in visited:
                    visited.add(owner[j])
                    queue.append(owner[j])
        while free is not None:
            i = previous[free]
            owner[free] = i
            old = assigned.get(i)
            assigned[i] = free
            free = old
    return assigned


def review(doc, register):
    if doc.units != register["units"]:
        raise ValueError("Opening register units differ from DXF $INSUNITS")
    layers = register["layers"]
    readings, unsupported = marker_entities(doc, layers)
    ox, oy = register["origin"]
    scale = register["units_per_pixel"]
    evidence = {"sheet": register["sheet"], "image_sha256": register["image_sha256"],
                "tolerance_px": register["tolerance_px"], "origin": [ox, oy], "units_per_pixel": scale,
                "units": doc.units, "pending_review": register["pending_review"], "categories": {}}
    if "calibration" in register:
        evidence["calibration"] = register["calibration"]
    failed = False
    uncertain = bool(register["pending_review"])
    for kind, layer in layers.items():
        actual = readings[layer.casefold()]
        expected = [item for item in register["openings"] if item["kind"] == kind]
        for marker in actual:
            x, y = marker["center"]
            marker["pixel"] = (unproject(register["calibration"],[x,y]) if "calibration" in register
                               else [(x-ox)/scale, (oy-y)/scale])
            if not all(map(math.isfinite, marker["pixel"])):
                raise ValueError("Opening registration produces non-finite image coordinates")
        unknown = sorted(unsupported[layer.casefold()] | unsupported[None])
        pairs = match_points(expected, actual, register["tolerance_px"])
        used = set(pairs.values())
        rows = []
        for i, item in enumerate(expected):
            marker = actual[pairs[i]] if i in pairs else None
            rows.append({**item, "marker": marker,
                         "status": "MATCH" if marker else ("NOT_TESTED" if unknown else "MISSING"),
                         "distance_px": math.dist(item["pixel"], marker["pixel"]) if marker else None})
        extra = [m for j, m in enumerate(actual) if j not in used]
        failed |= bool(extra) or (len(pairs) != len(expected) and not unknown)
        uncertain |= bool(unknown)
        evidence["categories"][kind] = {"layer": layer, "matched": len(pairs), "expected": len(expected),
                                       "actual": len(actual), "openings": rows, "unexpected": extra,
                                       "unmeasured": unknown}
    evidence["status"] = "FAILED" if failed else "REVIEW_REQUIRED" if uncertain else "PASSED"
    return evidence
