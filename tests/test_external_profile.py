"""Reopen a board outline and mounting holes transcribed from Raspberry Pi's mechanical PDF."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

from test_release_acceptance import ROOT, invoke

sys.path.insert(0, str(ROOT / "scripts"))
from capabilities import probe, read_freecad_edges

CASE = ROOT / "tests/raspberry-pi-zero"
FREECAD = probe()["commands"]["FreeCADCmd"]


def assess(edges, ref):
    holes = sorted((e for e in edges if e["kind"] == "circle"), key=lambda h: h["center"])
    holes = sorted(holes[:2], key=lambda h: h["center"][1]) + sorted(holes[2:], key=lambda h: h["center"][1])
    corners = sorted((e for e in edges if e["kind"] == "arc"), key=lambda h: h["center"])
    if len(holes) != 4 or len(corners) != 4 or len(edges) != 12:
        raise ValueError(f"Expected 4 holes and 4 fillets among 12 edges, read {len(holes)}, {len(corners)}, {len(edges)}")
    checks = []
    def record(name, measured, expected):
        checks.append(dict(name=name, actual=measured, expected=expected,
                           passed=abs(measured-expected) <= ref["digital_readback_tolerance"]))
    bounds = [e["bounds"] for e in edges]
    lo_x, lo_y = min(b[0] for b in bounds), min(b[1] for b in bounds)
    hi_x, hi_y = max(b[2] for b in bounds), max(b[3] for b in bounds)
    record("datum x", lo_x, 0)
    record("datum y", lo_y, 0)
    record("board width", hi_x-lo_x, ref["width"])
    record("board height", hi_y-lo_y, ref["height"])
    for i, (hole, arc) in enumerate(zip(holes, corners)):
        x, y = hole["center"]
        record(f"hole {i+1} diameter", 2*hole["radius"], ref["hole_diameter"])
        record(f"hole {i+1} X edge offset", x-lo_x if i < 2 else hi_x-x, ref["edge_offset"])
        record(f"hole {i+1} Y edge offset", y-lo_y if i%2 == 0 else hi_y-y, ref["edge_offset"])
        record(f"corner {i+1} radius", arc["radius"], ref["corner_radius"])
    pts = [h["center"] for h in holes]
    for left, right in [(0,2), (1,3)]:
        record("horizontal hole pitch", pts[right][0]-pts[left][0], ref["horizontal_center_distance"])
    for lower, upper in [(0,1), (2,3)]:
        record("vertical hole pitch", pts[upper][1]-pts[lower][1], ref["vertical_center_distance"])
    return checks


@unittest.skipUnless(FREECAD, "Optional FreeCAD console required for second reader")
class ExternalMechanicalDrawing(unittest.TestCase):
    def test_zero_board(self):
        expected = (CASE/"expected.json").read_bytes()
        self.assertEqual(hashlib.sha256(expected).hexdigest(), "761b3bb365a05a2fe81cf8f3f533e398f1ac2033faa72e8b5731045abb9fc40e")
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)/"board"
            p = invoke("draft.py", CASE/"order.json", output)
            self.assertEqual(p.returncode, 0, p.stderr)
            data = read_freecad_edges(FREECAD, output/"drawing.dxf")
            checks = assess(data["edges"], json.loads(expected))
            self.assertEqual([c for c in checks if not c["passed"]], [])
