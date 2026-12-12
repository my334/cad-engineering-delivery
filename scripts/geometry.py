"""Independent local checks. Expectations and numerical tolerances come from a job, never a particular exam."""
import math
from collections import Counter
from ezdxf.math import Vec3

def segment_check(entities,a,b,tol,mode='continuous'):
    if not (math.isfinite(tol) and tol>0 and mode in ('continuous','single','opening')): raise ValueError('invalid check config')
    a,b=Vec3(a),Vec3(b); span=(b-a).magnitude
    if not math.isfinite(span) or span<=2*tol: raise ValueError('degenerate reference')
    u=(b-a)/span; intervals=[]
    exact = False
    for e in entities:
        if e.dxftype()!='LINE': continue
        p,q=e.dxf.start,e.dxf.end
        if not all(map(math.isfinite, (*p, *q))):
            raise ValueError("Non-finite LINE coordinate")
        if max((p-a).cross(u).magnitude,(q-a).cross(u).magnitude)>tol: continue
        lo,hi=sorted(((p-a).dot(u),(q-a).dot(u)))
        if hi-lo<=tol: continue
        intervals.append((lo,hi,e.dxf.handle))
        if mode == 'single':
            exact |= min(max(p.distance(a), q.distance(b)), max(q.distance(a), p.distance(b))) <= tol
    hits=sorted((max(0,l),min(span,h),handle or '') for l,h,handle in intervals if min(span,h)-max(0,l)>tol)
    if mode=='opening':
        left=any(abs(h)<=tol and l<-tol for l,h,_ in intervals);right=any(abs(l-span)<=tol and h>span+tol for l,h,_ in intervals)
        return {'pass':left and right and not hits,'endpoints':[left,right],'intrusions':hits,'expected_span':span}
    covered=0.; gaps=[]; overlap=[]
    for lo,hi,handle in hits:
        if lo>covered+tol: gaps.append([covered,lo])
        if lo<covered-tol: overlap.append([lo,min(covered,hi)])
        covered=max(covered,hi)
    if covered<span-tol:gaps.append([covered,span])
    # For a single selectable line, check untrimmed endpoints, not just clipped coverage.
    single=len(hits)==1 and exact
    return {'pass':not gaps and not overlap and (mode!='single' or single),'gaps':gaps,'overlap':overlap,'pieces':len(hits),'expected_span':span,'handles':[h for _,_,h in hits]}

def circle_tangent_to_segment(arc,line,endpoint,tol,angular_tol):
    p=Vec3(endpoint); c=arc.ocs().to_wcs(arc.dxf.center); r=arc.dxf.radius; a,b=line.dxf.start,line.dxf.end
    if not (math.isfinite(tol) and tol>0 and type(angular_tol) in (float,int)
            and math.isfinite(angular_tol) and 0<=angular_tol<90): raise ValueError("invalid tolerances")
    if not all(map(math.isfinite, (*p, *a, *b, *c, r))) or (arc.end_point-arc.start_point).magnitude <= tol:
        return {'pass':False,'reason':'non-finite geometry or degenerate arc'}
    normal=Vec3(arc.dxf.extrusion).normalize()
    if (b-a).magnitude<=tol or r<=tol: return {'pass':False,'reason':'degenerate'}
    ends=[arc.start_point,arc.end_point]; arc_end_error=min((p-q).magnitude for q in ends);line_end_error=min((p-q).magnitude for q in (a,b))
    radius_error=abs((p-c).magnitude-r)
    plane_error=abs((p-c).dot(normal)); line_plane_error=abs((b-a).normalize().dot(normal))
    if line_plane_error>math.sin(math.radians(angular_tol))+1e-12: return {'pass':False,'reason':'line outside arc plane','line_plane_error':line_plane_error}
    if (p-c).magnitude<=tol:return {'pass':False,'reason':'degenerate radius vector'}
    actual = min(ends, key=p.distance)
    joint_error = min(actual.distance(a), actual.distance(b))
    dot = abs((actual-c).normalize().dot((b-a).normalize()))
    error_deg = math.degrees(math.asin(min(1.,dot)))
    return {'pass': max(arc_end_error,line_end_error,joint_error,radius_error,plane_error)<=tol
            and error_deg<=angular_tol, 'arc_end_error':arc_end_error, 'line_end_error':line_end_error,
            'radius_error':radius_error, 'joint_error':joint_error, 'tangent_error_deg':error_deg}
