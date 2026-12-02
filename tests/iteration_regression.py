import sys, json, time, statistics, hashlib, tempfile, pathlib, subprocess, random, math
from collections import Counter
import ezdxf
from ezdxf.math import Vec3
root=pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0,str(root/'scripts'))
from verify import verify
from verify_geometry import check
from geometry import circle_tangent_to_segment
from plate import Plate,draw,check as plate_check
base={'geometry_tolerance':1e-6,'insunits':4,'required_layers':['EDGE']}
rows=[]
def fixture():
 d=ezdxf.new('R2010');d.units=4;d.layers.new('EDGE',dxfattribs={'lineweight':50});d.modelspace().add_line((0,0),(20,0),dxfattribs={'layer':'EDGE'});return d

def add(name,expected,fn,category):
 s=time.perf_counter()
 try: actual,detail=fn()
 except Exception as e: actual='ERROR';detail=repr(e)
 rows.append(dict(id=name,category=category,expected=expected,actual=actual,matched=actual==expected,detail=detail,ms=round((time.perf_counter()-s)*1000,3)))

def structural(d,cfg=None):
 r=verify(d, cfg or base);bad=[c['id'] for c in r['checks'] if c['status']=='FAIL'];unknown=[c['id'] for c in r['checks'] if c['status']!='PASS' and c['status']!='FAIL'];return ('FAIL' if bad else 'NOT_TESTED' if unknown else 'PASS'),bad+unknown

def mut(change,cfg=None):
 d=fixture();change(d);return structural(d,cfg)
add('S01-clean','PASS',lambda:structural(fixture()),'structure')
add('S02-duplicate','FAIL',lambda:mut(lambda d:d.modelspace().add_line((20,0),(0,0),dxfattribs={'layer':'EDGE'})),'structure')
add('S03-zero','FAIL',lambda:mut(lambda d:d.modelspace().add_line((1,1),(1,1),dxfattribs={'layer':'EDGE'})),'structure')
add('S04-units','FAIL',lambda:mut(lambda d:setattr(d,'units',6)),'structure')
add('S05-case-insensitive-layer','PASS',lambda:structural(fixture(),{**base,'required_layers':['edge']}),'structure')
for flag in ('lock','freeze','off'):
 add('S06-'+flag,'FAIL',lambda flag=flag:mut(lambda d:getattr(d.layers.get('EDGE'),flag)(),{**base,'editable_layers':['EDGE']}),'structure')
add('S07-paper-duplicate','FAIL',lambda:mut(lambda d:[d.layout().add_line((0,0),(5,0),dxfattribs={'layer':'EDGE'}) for _ in range(2)]),'structure')
def anonymous(d):
 b=d.blocks.new('*U99');b.add_line((0,0),(0,0),dxfattribs={'layer':'EDGE'});d.modelspace().add_blockref(b.name,(0,0))
add('S08-anonymous-block-zero','FAIL',lambda:mut(anonymous),'structure')
def unused(d):
 d.modelspace().delete_all_entities();b=d.blocks.new('UNUSED');b.add_line((0,0),(5,0),dxfattribs={'layer':'EDGE'})
add('S09-unused-block-only','FAIL',lambda:mut(unused),'structure')
rule={**base,'layer_rules':{'EDGE':{'lineweight':50,'linetype':'CONTINUOUS','color':7}},'bylayer_layers':['EDGE']}
add('D01-layer-rules-clean','PASS',lambda:structural(fixture(),rule),'drafting')
add('D02-layer-lineweight','FAIL',lambda:mut(lambda d:setattr(d.layers.get('EDGE').dxf,'lineweight',18),rule),'drafting')
add('D03-layer-color','FAIL',lambda:mut(lambda d:setattr(d.layers.get('EDGE'),'color',2),rule),'drafting')
add('D04-entity-override','FAIL',lambda:mut(lambda d:setattr(d.modelspace()[0].dxf,'lineweight',18),rule),'drafting')
# Dimension fixture: expected geometry from external job, not measurement in drawing.
def dimension(kind,override=False,shift=0):
 d=fixture();m=d.modelspace();m.add_line((0,1),(20,1),dxfattribs={'layer':'EDGE'});dm=m.add_linear_dim(base=(0,4),p1=(0+shift,1),p2=(20+shift,1),angle=0,dimstyle='Standard',override={'dimtxt':1});dm.render();e=dm.dimension
 if override:e.dxf.text='20'
 job={'tolerance':1e-6,'checks':[{'id':'dim','kind':'dimension','handle':e.dxf.handle,'measurement':20,'anchors':[[0,1,0],[20,1,0]]}]}
 r=check(d,job);return r['checks'][0]['status'],r['checks'][0]
add('D05-dimension-real','PASS',lambda:dimension('linear'),'dimension')
add('D06-dimension-override','FAIL',lambda:dimension('linear',True),'dimension')
add('D07-dimension-anchor-shift','FAIL',lambda:dimension('linear',False,2),'dimension')
# Local geometry: v2 existing test semantics, plus OCS non-default normal.
def tangent(tilted=False,not_tangent=False):
 d=fixture();m=d.modelspace();arc=m.add_arc((3,4,0),10,0,90,dxfattribs={'extrusion':(0,1,0) if tilted else (0,0,1)});p=arc.start_point;c=arc.ocs().to_wcs(arc.dxf.center);n=Vec3(arc.dxf.extrusion);v=n.cross(p-c).normalize();line=m.add_line(p,p+v*12+((p-c).normalize()*2 if not_tangent else Vec3(0,0,0)));r=circle_tangent_to_segment(arc,line,p,1e-6,.01);return ('PASS' if r['pass'] else 'FAIL'),r
add('G01-tangent-xy','PASS',lambda:tangent(),'geometry')
add('G02-tangent-ocs','PASS',lambda:tangent(True),'geometry')
add('G03-not-tangent-ocs','FAIL',lambda:tangent(True,True),'geometry')
# Run real geometry regressions from shipped suite and the plate source unchanged.
import runpy
old=runpy.run_path(str(root/'tests/test_geometry.py'))['run']();add('R01-existing-55-fixtures','PASS',lambda:('PASS' if all(x['pass_'] for x in old) else 'FAIL',{'cases':len(old),'passed':sum(x['pass_'] for x in old)}),'regression')
with tempfile.TemporaryDirectory() as td:
 for i, spec in enumerate([(100,50,8,60,10),(150,80,6,90,15),(37,20,3,20,5),(230,91,20,130,25),(70,28,2,32,8)]):
  def trial(spec=spec,i=i):
   p=Plate(*spec);path=pathlib.Path(td)/f'{i}.dxf';
   with path.open('w') as f:draw(p,f)
   r=plate_check(p,path,1e-6);return 'PASS',r
  add(f'R02-plate-{i+1}','PASS',trial,'regression')
# Time isolated structural checker with same 2000 lines, no CAD startup; alternate same number of trials externally.
times=[]
for i in range(15):
 d=fixture();m=d.modelspace()
 for j in range(2000):m.add_line((0,j+1),(20,j+1),dxfattribs={'layer':'EDGE'})
 s=time.perf_counter();r=verify(d,{**base,'editable_layers':['EDGE'],'layer_rules':{'EDGE':{'lineweight':50}}});times.append((time.perf_counter()-s)*1000)
report={'version':root.name,'python':sys.version.split()[0],'ezdxf':ezdxf.__version__,'cases':rows,'matched':sum(x['matched'] for x in rows),'total':len(rows),'structure_benchmark_ms':{'n':len(times),'median':statistics.median(times),'min':min(times),'max':max(times)}}
pathlib.Path(sys.argv[2]).write_text(json.dumps(report,ensure_ascii=False,indent=2)); print(json.dumps({k:v for k,v in report.items() if k!='cases'},ensure_ascii=False));print('mismatches:',[(x['id'],x['expected'],x['actual']) for x in rows if not x['matched']])

if report['matched'] != report['total']:
    sys.exit(1)
