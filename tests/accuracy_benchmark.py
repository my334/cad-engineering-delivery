"""Run unchanged against either skill directory. No internet or CAD host needed."""
import argparse
import json
import math
from pathlib import Path
import sys
import tempfile

import ezdxf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path,help="version under test")
    args = parser.parse_args()
    sys.path.insert(0,str(args.root.resolve()/"scripts"))
    from draw_from_order import check_drawing, generate
    from deliver import structured_order
    from verify_geometry import check
    from run import VERSION
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        def reopen(doc):
            path = tmp/"reading.dxf"
            doc.saveas(path)
            return ezdxf.readfile(path)

        def save(rule, index):
            req = dict(id="design",statement="geometry benchmark",locator="analytic",checks=[rule])
            order = dict(format="cad-order-1",units=4,geometry_tolerance=.001,
                         requirements=[req],scope="complete-modelspace")
            source = tmp/"order.json"
            source.write_text(json.dumps(order))
            output = tmp/f"drawing-{index}.dxf"
            generate(source,output)
            return ezdxf.readfile(output), structured_order(source.read_bytes())

        cases = []
        # Both versions receive identical DXF perturbations. The two scopes have distinct criteria.
        def record(scope, name, expected, observed):
            cases.append(dict(scope=scope,case=name,expected=expected,accepted=observed,correct=expected==observed))

        for i,flag in enumerate(("normal","hidden","off","frozen","insert")):
            d = ezdxf.new(units=4)
            d.layers.new("E")
            m = d.modelspace()
            a = m.add_line((0,0),(10,0),dxfattribs={"layer":"E"})
            b = m.add_line((20,0),(30,0),dxfattribs={"layer":"E"})
            if flag == "hidden":
                a.dxf.invisible = 1
            if flag == "off":
                d.layers.get("E").off()
            if flag == "frozen":
                d.layers.get("E").freeze()
            if flag == "insert":
                d.blocks.new("B").add_line((0,0),(10,0),dxfattribs={"layer":"E"})
                m.add_blockref("B",(10,0))
            job = dict(tolerance=.001,checks=[dict(id="a",kind="opening",layer="E",a=[10,0],b=[20,0])])
            record("geometry","opening-"+flag,flag=="normal",check(reopen(d),job)["checks"][0]["status"]=="PASS")
        for flag in ("clean","hidden-line","hidden-arc"):
            d = ezdxf.new(units=4)
            line = d.modelspace().add_line((5,0),(5,10))
            arc = d.modelspace().add_arc((0,0),5,0,90)
            line.dxf.invisible = int(flag=="hidden-line")
            arc.dxf.invisible = int(flag=="hidden-arc")
            rule = dict(kind="tangent",id="touch",arc_handle=arc.dxf.handle,line_handle=line.dxf.handle,
                        endpoint=[5,0],angular_tolerance_deg=.001)
            result = check(reopen(d),dict(tolerance=.001,checks=[rule]))
            record("geometry","tangent-"+flag,flag=="clean",result["checks"][0]["status"]=="PASS")
        bolt = dict(id="c",kind="bolt-circle",layer="H",count=4,pitch_diameter=20,
                    hole_diameter=2,center=[0,0],start_deg=0)
        for n,shift in enumerate((0,.0008)):
            d,_ = save(bolt,"chord"+str(n))
            holes = list(d.modelspace())
            holes[0].translate(0,-shift,0)
            holes[1].translate(-shift,0,0)
            status = check(reopen(d),dict(tolerance=.001,checks=[bolt]))["checks"][0]["status"]
            record("geometry","chord-"+str(shift),not shift,status=="PASS")

        errors = []
        axis_errors = []
        # Exact reference positions for four cardinal holes, analytic diagonal controls.
        for i in range(48):
            radius = (2.5,5,11,26,54,73)[i%6]
            phase = i//6
            rule = dict(bolt,pitch_diameter=2*radius,start_deg=phase*45)
            d, _ = save(rule,i)
            delta = math.sqrt(.5)*radius
            base = [(radius,0),(delta,delta),(0,radius),(-delta,delta),
                    (-radius,0),(-delta,-delta),(0,-radius),(delta,-delta)]
            expected = [base[(phase+2*j)%8] for j in range(4)]
            observed = [tuple(e.dxf.center)[:2] for e in d.modelspace()]
            worst = max(min(math.dist(p,q) for q in observed) for p in expected)
            errors.append(worst)
            if phase%2==0:
                axis_errors.append(worst)
        for n,delta in enumerate((0, .5e-6, 2e-6, 1e-5, .0001, .0009, .0011)):
            d, contract = save(dict(kind="circle-pattern",id="c",layer="H",diameter=2,centers=[[0,0]]),
                               "drift"+str(n))
            d.modelspace()[0].translate(delta,0,0)
            try:
                check_drawing(reopen(d),*contract)
                accepted = True
            except ValueError:
                accepted = False
            record("numerical_target",f"shift {delta:g} mm",delta<=1e-6,accepted)
        print(json.dumps(dict(version=VERSION,units="mm",project_tolerance=.001,numerical_target=.000001,
                              generated=len(errors),within_target=sum(e<=1e-6 for e in errors),
                              peak_center_error=max(errors),peak_cardinal_error=max(axis_errors),
                              cases=cases),indent=2,allow_nan=False))


if __name__ == "__main__":
    main()
