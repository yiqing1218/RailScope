import json, math, runpy
from pathlib import Path
from shapely.geometry import Point
P=Path.cwd(); g=runpy.run_path('apply-dated-reuse.py');b=g['opened'](g['BASE']);m=g['opened'](g['CAN'])
from throat import load_region,xy_of
from frontier_exact import sources,rail_rows,contact
from directed_port_witnesses import directed_port_witnesses as follow
x=P/'r229-g339-preview-verified'; d=g['opened'](x/'research.sqlite')
a,z=xy_of(b,'BJP'),xy_of(b,'BXP'); C=g['Scoped'](m,b,());gs,_=sources(m)
load_region(C,(min(a[0],z[0])-.08,min(a[1],z[1])-.06,max(a[0],z[0])+.08,max(a[1],z[1])+.06))
q=g['rd'](x/'cases.json')[0]
ids=json.loads(d.execute('select parts from corridor where id=?',(q['corridor'],)).fetchone()[0])
L=[tuple(map(tuple,json.loads(d.execute('select edges from leg where id=?',(j,)).fetchone()[0]))) for j in ids]
K={}
for eid,v in C.graph.edges.items():
 t=json.loads(m.execute('select tags from source_object where ref=?',(gs(eid)[0],)).fetchone()[0])
 if v[3] not in ('yard','unknown') and t.get('service') not in ('spur','yard') and t.get('access') not in ('no','private') and t.get('passenger')!='no' and t.get('usage')!='freight':K[eid]=v
def turn(n,p,t):
 return n not in C.search.crossings and C.search.turn(n,p,t)
Z=tuple(L[1][0][:3]);O=tuple(L[0][0][:3]); assert all(n in C.search.crossings for s in ('osm:node:8809676319','osm:node:8742536056','osm:node:10101726529') for n, in m.execute('select id from node where source_ref=?',(s,)))
def from_departure(O):
 r,info=follow(K,C.graph.adjacency,turn,O,(Z,))
 if Z not in r:return None
 p=r[Z][1]
 if not all(C.edge(e) is None for u in (p,*L[1:]) for e,*_ in u):return None
 if not C.search.validate([p,*L[1:]]):return None
 S=0.
 for e,d,f,t in p:
  v=K[e];S+=3.6*v[2]*abs(t-f)/min(C.cap.get(e) or 120,60 if v[3] in ('siding','crossover') else 120)
 if S>840:return None
 v=contact(m,gs,'BJP',O[0],O[2]); assert v['positive']
 return dict(port=O,meters=r[Z][0],seconds=S,platform=v['positive'],path=p)
exact=from_departure(O);opts={}
if not exact:
 x,y=a; sx=111195*math.cos(math.radians(y))
 for e,_ in rail_rows(m,(x-.014,y-.009,x+.014,y+.009)):
  if e not in K or K[e][2]<4 or K[e][3] in ('crossover',):continue
  A=gs(e)[1]
  B=[]
  for f in (i/36 for i in range(1,36)):
   p=A.interpolate(f,normalized=True)
   if math.hypot((x-p.x)*sx,(y-p.y)*111195)>660:continue
   if contact(m,gs,'BJP',e,f)['positive']:B.append(f)
  if not B:continue
  for d in (True,False):
   if K[e][4 if d else 5]:opts[(e,d,B[len(B)//2])]=None
if not exact:
 for edges, in b.execute("select edges from leg where origin='BJP' and destination='BXP'"):
  a=next((tuple(y[:3]) for y in json.loads(edges) if abs(y[2]-y[3])>1e-8),None)
  if a and a[0] in K and 0<a[2]<1 and contact(m,gs,'BJP',a[0],a[2])['positive']:opts[a]=None
result=[] if exact is None else [exact]
for p in opts:
 if r:=from_departure(p):result.append(r)
report=dict(read_only=True,graph=g['graph_sig'](),exact=exact,visible_bjp_ports=len(opts),bypass_candidates=result)
with (P/'R232-g339-fully-diamond-free-v2.json').open('x',encoding='utf8') as f:f.write(g['js'](report)+'\n')
print(g['js']({k:(len(v) if k=='bypass_candidates' else v) for k,v in report.items()}))
