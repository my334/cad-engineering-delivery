"""Configuration-driven structural and drafting verification of the delivered DXF.
Rule expectations must be supplied independently of the drawing.
"""
from collections import Counter
from math import isfinite

NATIVE={'LINE','ARC','CIRCLE','LWPOLYLINE','POLYLINE','SPLINE','ELLIPSE','HATCH'}
RASTER={'IMAGE','OLE2FRAME','PDFUNDERLAY','DGNUNDERLAY','DWFUNDERLAY'}

def verify(doc,cfg):
    tol=cfg['geometry_tolerance']; checks=[]
    def add(id,ok,detail):checks.append(dict(id=id,status='PASS' if ok else 'FAIL',detail=detail))
    if type(tol) not in (int,float) or not isfinite(tol) or tol<=0:raise ValueError('invalid tolerance')
    if type(cfg['insunits']) is not int or not 0<=cfg['insunits']<=24:raise ValueError('invalid unit code')
    for k in ('required_layers','editable_layers','bylayer_layers','plottable_layers'):
        if k in cfg and (not isinstance(cfg[k],list) or any(not isinstance(x,str) or not x for x in cfg[k])):raise ValueError('invalid '+k)
    # audit() can repair the in-memory document. Inspect first; never save an audited original.
    m=doc.modelspace(); layers={l.dxf.name.casefold():l for l in doc.layers}; names=set(layers)
    required={x.casefold() for x in cfg.get('required_layers',[])}; editable={x.casefold() for x in cfg.get('editable_layers',[])}; bylayer={x.casefold() for x in cfg.get('bylayer_layers',[])}
    if 'modelspace_inventory' in cfg:
        inventory = cfg['modelspace_inventory']
        if not isinstance(inventory,dict) or not inventory:
            raise ValueError('Expected a modelspace inventory by dedicated layer')
        expected = {}
        for layer, types in inventory.items():
            if not isinstance(layer,str) or not layer.strip() or layer.casefold() in expected:
                raise ValueError('Invalid or ambiguous inventory layer')
            if not isinstance(types,dict) or not types or any(not isinstance(t,str) or not t.isupper()
                    or type(n) is not int or n <= 0 for t,n in types.items()):
                raise ValueError('Expected positive counts by DXF type')
            expected[layer.casefold()] = types
        actual = {}
        for e in m:
            actual.setdefault(e.dxf.layer.casefold(),Counter())[e.dxftype()] += 1
        differences = {k:{'expected':expected.get(k,{}),'actual':actual.get(k,{})}
                       for k in sorted(actual.keys()|expected.keys()) if actual.get(k,{})!=expected.get(k,{})}
        add('MODELSPACE_INVENTORY',not differences,differences)
    add('UNITS',doc.units==cfg['insunits'],{'actual':doc.units,'expected':cfg['insunits']})
    add('LAYER_SCHEMA',not(required-names),{'missing':sorted(required-names)})
    if 'plottable_layers' in cfg:
        no_plot = [name for name in cfg['plottable_layers'] if name.casefold() not in layers
                   or not layers[name.casefold()].dxf.plot]
        add('PLOTTABLE_LAYERS',not no_plot,no_plot)
    if 'editable_layers' in cfg:
        bad=[]
        for k in sorted(editable):
            l=layers.get(k)
            if l is None or l.is_locked() or l.is_frozen() or l.is_off():bad.append(k)
        add('EDITABLE_LAYERS',not bad,bad)
    if 'layer_rules' in cfg:
        bad=[]
        if not isinstance(cfg['layer_rules'],dict):raise ValueError('invalid layer_rules')
        for name,rule in cfg['layer_rules'].items():
            l=layers.get(name.casefold())
            if not isinstance(rule,dict) or set(rule)-{'color','linetype','lineweight'}:raise ValueError('unsupported layer rule')
            if l is None:bad.append({'layer':name,'missing':True});continue
            for attr,expected in rule.items():
                actual=l.color if attr=='color' else getattr(l.dxf,attr)
                ok=actual.casefold()==expected.casefold() if attr=='linetype' and isinstance(actual,str) and isinstance(expected,str) else actual==expected
                if not ok:bad.append({'layer':name,'attribute':attr,'expected':expected,'actual':actual})
        add('LAYER_PROPERTIES',not bad,bad)
    # Follow INSERT references with a visited set, including anonymous and nested blocks.
    # Unused definitions may be audited but cannot prove a model contains visible geometry.
    blocks={b.name.casefold():b for b in doc.blocks if not b.name.casefold().startswith(('*model_space','*paper_space'))}
    def reachable(roots):
        todo=list(roots); visited=set(); out=[]
        while todo:
            layout=todo.pop();out.append(layout)
            for e in layout:
                if e.dxftype()=='INSERT':
                    name=e.dxf.name.casefold()
                    if name in blocks and name not in visited:visited.add(name);todo.append(blocks[name])
        return out,visited
    active_model,_=reachable([m]);active,used=reachable(list(doc.layouts))
    # preserve the previous hygiene scope for named unused definitions; skip generated dimension graphics unless explicitly inserted
    scan=active+[b for k,b in blocks.items() if k not in used and not k.startswith('*')]
    zero=[];duplicates=[];raster=[];undefined=[];overrides=[];counts=Counter()
    invalid_geometry=[]
    for layout in scan:
        seen=set()
        for e in layout:
            t=e.dxftype();counts[t]+=1;h=e.dxf.handle;layer=e.dxf.layer.casefold()
            if layer not in names:undefined.append(h)
            if t in RASTER:raster.append(h)
            if layer in bylayer and (e.dxf.get('color',256)!=256 or e.dxf.get('linetype','BYLAYER').casefold()!='bylayer' or e.dxf.get('lineweight',-1)!=-1 or e.dxf.hasattr('true_color')):overrides.append(h)
            if t in ('CIRCLE','ARC'):
                values = [*e.dxf.center,e.dxf.radius,*e.dxf.extrusion]
                if t=='ARC':
                    values.extend([e.dxf.start_angle, e.dxf.end_angle])
                if (not all(map(isfinite,values)) or e.dxf.radius<=0
                        or (t=='ARC' and e.dxf.start_angle==e.dxf.end_angle)):
                    invalid_geometry.append(h)
            if t=='LWPOLYLINE' and (len(e)<2 or not all(isfinite(v) for p in e for v in p)):
                invalid_geometry.append(h)
            if t=='LINE':
                a,b=tuple(e.dxf.start),tuple(e.dxf.end)
                if not all(map(isfinite,(*a,*b))):
                    invalid_geometry.append(h)
                if (e.dxf.end-e.dxf.start).magnitude<=tol:zero.append(h)
                key=(layer,min(a,b),max(a,b))
                if key in seen:duplicates.append(h)
                seen.add(key)
    add('FINITE_BASIC_GEOMETRY',not invalid_geometry,invalid_geometry)
    add('LAYER_REFERENCES',not undefined,undefined)
    add('ZERO_LENGTH_LINE',not zero,zero)
    add('EXACT_DUPLICATE_LINE',not duplicates,duplicates)
    add('NO_EXTERNAL_RASTER_OR_UNDERLAY',not raster,raster)
    add('NATIVE_GEOMETRY_PRESENT',any(e.dxftype() in NATIVE for layout in active_model for e in layout),dict(counts))
    if 'bylayer_layers' in cfg:add('BYLAYER_PROPERTIES',not overrides,overrides)
    audit=doc.audit();add('DXF_AUDIT',not audit.errors and not audit.fixes,{'errors':len(audit.errors),'fixes':len(audit.fixes)})
    return {'checks':checks,'not_tested':['transformed block geometry and cross-instance intersections','task-specific geometry and endpoint matching','dimension-to-feature correspondence unless explicit local job','projection and professional standards','DWG native GUI editability','full Skill A/B performance']}
