"""Similarity registration of raster controls to model XY with held-out errors."""
import argparse
import json
import math
from pathlib import Path

from run import read_config
from service_job import number


def complex_pair(point):
    if not isinstance(point, list) or len(point) != 2:
        raise ValueError("Expected a coordinate pair")
    return complex(*(number(n,"coordinate") for n in point))


def pair(v):
    if not math.isfinite(v.real) or not math.isfinite(v.imag):
        raise ValueError("Non-finite registration result")
    return [v.real, v.imag]


def fit(points):
    # Invert image Y exactly once. Never choose reflection, shear or perspective to reduce residuals.
    mean_p = sum(p for p,q in points)/len(points)
    mean_q = sum(q for p,q in points)/len(points)
    denominator = math.fsum(abs(p-mean_p)**2 for p,q in points)
    if not denominator:
        raise ValueError("Degenerate control points")
    a = sum((p-mean_p).conjugate()*(q-mean_q) for p,q in points)/denominator
    if not abs(a)>0 or not math.isfinite(abs(a)):
        raise ValueError("Invalid model scale")
    return a, mean_q-a*mean_p


def calibrate(controls, limit):
    if number(limit,"maximum residual in pixels")<=0 or not isinstance(controls,list) or len(controls)<3:
        raise ValueError("Expected three or more controls and positive residual limit")
    points = []
    for item in controls:
        if not isinstance(item,dict) or set(item)!={"pixel","model"}:
            raise ValueError("Each control requires pixel and model")
        points.append((complex_pair(item["pixel"]).conjugate(),complex_pair(item["model"])))
    for coord in zip(*points):
        if len(set(coord))!=len(points):
            raise ValueError("Duplicate calibration control")
        origin = coord[0]
        axis = max(coord,key=lambda v:abs(v-origin))-origin
        if max(abs(((p-origin)/axis).imag) for p in coord) <= 1e-8:
            raise ValueError("Spread non-collinear controls across the view")
    a,b = fit(points)
    readings = []
    for i,(p,q) in enumerate(points):
        u,v = fit(points[:i]+points[i+1:])
        readings.append(dict(**controls[i], error_px=abs((q-b)/a-p), held_out_px=abs((q-v)/u-p)))
    worst = max(max(r["error_px"],r["held_out_px"]) for r in readings)
    if not math.isfinite(worst) or worst>limit:
        raise ValueError(f"Registration residual {worst:g} px exceeds {limit:g} px. Check scale, datum and distortion")
    return dict(origin=pair(b), axis=pair(a), units_per_pixel=abs(a), angle_deg=math.degrees(math.atan2(a.imag,a.real)),
                maximum_error_px=worst, limit_px=limit, controls=readings)


def project(calibration, pixel):
    return pair(complex_pair(calibration["origin"]) +
                complex_pair(calibration["axis"])*complex_pair(pixel).conjugate())


def unproject(calibration, model):
    return pair(((complex_pair(model)-complex_pair(calibration["origin"]))/complex_pair(calibration["axis"])).conjugate())


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    args = parser.parse_args()
    try:
        data, digest = read_config(args.spec)
        if set(data)!={"controls","limit_px","pixels"}:
            raise ValueError("Supply controls, limit_px and pixels")
        result = calibrate(data["controls"],data["limit_px"])
        result["estimates"] = [dict(pixel=p,model=project(result,p)) for p in data["pixels"]]
        result["input_sha256"] = digest
        print(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
    except (OSError, ValueError, TypeError, ArithmeticError) as exc:
        parser.exit(1,str(exc)+"\n")
