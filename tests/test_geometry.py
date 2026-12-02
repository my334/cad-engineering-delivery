import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from geometry import segment_check,circle_tangent_to_segment
from pathlib import Path
import ezdxf,json,math
from ezdxf.math import Vec3
ROOT=Path(__file__).resolve().parent

def run():
 results=[]
 for i,(length,gap,theta,tx,ty) in enumerate([(4760,825,0,10,-40),(3890,1025,.6,-200,71),(5.8,1.7,1.1,.8,2.1),(12000,1350,.2,50,90),(90,17,-.5,-30,10)]):
  def p(x,y=0):return (tx+x*math.cos(theta)-y*math.sin(theta),ty+x*math.sin(theta)+y*math.cos(theta))
  t=1e-6;start=length*.4;end=start+gap
  for kind in ['clean','split','gap','overlap','endpoint','overrun','opening_filled','opening_shifted']:
   d=ezdxf.new();m=d.modelspace(); l=[];op=[]
   def line(a,b):return m.add_line(p(a),p(b))
   if kind=='split':l=[line(0,length/2),line(length/2,length)]
   elif kind=='gap':l=[line(0,length/2),line(length/2+gap*.01,length)]
   elif kind=='overlap':l=[line(0,length/2+gap*.01),line(length/2,length)]
   elif kind=='endpoint':l=[line(gap*.01,length)]
   elif kind=='overrun':l=[line(-gap*.01,length)]
   else:l=[line(0,length)]
   op=[line(0,start),line(end,length+gap)]
   if kind=='opening_filled':op.append(line(start,end))
   if kind=='opening_shifted':op[-1].dxf.start=Vec3(p(end+gap*.01))
   # Each variant tested against both independent contracts, with exact expected behavior.
   a=segment_check(l,p(0),p(length),t,'single');b=segment_check(op,p(start),p(end),t,'opening');c=segment_check(l,p(0),p(length),t,'continuous')
   expected=[kind not in ('split','gap','overlap','endpoint','overrun'),kind not in ('opening_filled','opening_shifted'),kind not in ('gap','overlap','endpoint')]
   actual=[a['pass'],b['pass'],c['pass']];results.append(dict(case=i,kind=kind,expected=expected,actual=actual,pass_=expected==actual,checks=[a,b,c]))
 for r in [8,13.4,35,180,1200]:
  for kind in ['clean','angle','disjoint']:
   d=ezdxf.new();m=d.modelspace();arc=m.add_arc((0,0),r,0,90); p=(r,0); line=m.add_line((r,0 if kind!='disjoint' else .2),(r+(.2*r if kind=='angle' else 0),r)); check=circle_tangent_to_segment(arc,line,p,1e-6,.001);results.append(dict(radius=r,kind=kind,expected=kind=='clean',actual=check['pass'],pass_=(kind=='clean')==check['pass'],checks=[check]))
 return results
if __name__=='__main__':
 r=run(); assert all(x['pass_'] for x in r); print(f'{len(r)} geometry fixtures passed')
