"""Rebuild Guangzhou-station to eastern Guangdong references using named real passenger ports."""
import collections,functools,itertools,json,math,runpy,os
from pathlib import Path
from shapely.geometry import Point
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,contact,travel,canon,rail_rows,dp
from throat import load_region,xy_of
from directed_port_witnesses import directed_port_witnesses as follow
b=g['opened'](g['BASE']);m=g['opened'](g['CAN']);c=g['Scoped'](m,b,())
load_region(c,(112.90,22.50,114.30,23.55))
gs,_=sources(m)
K={}
for e,a in c.graph.edges.items():
 v=g['one'](m,'select tags from source_object where ref=?',(gs(e)[0],))
 if not v:continue
 t=json.loads(v[0])
 if t.get('railway')=='rail' and t.get('railway:traffic_mode')!='freight' and t.get('usage')!='freight' and t.get('passenger')!='no' and t.get('service') not in ('yard','spur') and t.get('access') not in ('no','private'):K[e]=a
print('admitted regional rails',len(K),flush=True)
prior=json.loads((P.parent/'r140-guangzhou-passenger'/'faces-national.json').read_text('utf8'))['faces']
@functools.lru_cache(None)
def tags(e):
 r=g['one'](m,'select tags from source_object where ref=?',(gs(e)[0],))
 return json.loads(r[0]) if r else {}
@functools.lru_cache(None)
def feet(st,e,f):return contact(m,gs,st,e,f)['positive']
@functools.lru_cache(None)
def ports(st):
 if st=='SZQ':
  raw=json.loads((P/'R207-shenzhen-real-platform-breakdown.json').read_text('utf8'))
  out={}
  for ref in sorted({a[0] for a in raw}):
   V=[a for a in raw if a[0]==ref and a[-2]=='mapped_edge_clear' and a[3] in K]
   if len(V)<3:continue
   V.sort(key=lambda a:a[4])
   for n in (len(V)//4,len(V)//2,3*len(V)//4):
    q=V[n];assert q[6] in feet(st,q[3],q[4])
    for d in (True,False):
     if K[q[3]][4 if d else 5]:out[(q[3],d,q[4])]=[q[6]]
  print('SZQ physical-face witness ports',len(out),flush=True)
  return out
 x,y=xy_of(b,st);center=Point(x,y);sx=111195*math.cos(math.radians(y))
 nam=g['one'](b,'select name from station where id=?',(st,))[0]
 res={}
 def add(e,f,pro,rank):
  if e not in K or not 1e-8<f<1-1e-8:return
  for d in (True,False):
   if K[e][4 if d else 5]:
    key=(e,d,f)
    if key not in res:res[key]=(rank,pro)
 for q in prior.get(st,[]):
  e,f=q['edge'],q['frac']
  if e in K and (v:=feet(st,e,f)):add(e,f,v,0)
 es=[(e,gs(e)) for e,_ in rail_rows(m,(x-.019,y-.017,x+.019,y+.017)) if e in K]
 by=collections.defaultdict(list)
 for e,(source,X) in es:
  if source.startswith('osm:way:') and X.distance(center)<.014:by[int(source.split(':')[-1])].append((e,X))
 for way,edges in by.items():
  raw=g['one'](m,'select node_ids from source_way where osm_id=?',(way,))
  if not raw:continue
  for n,x0,y0,T in m.execute("""select osm_id,longitude,latitude,tags from json_each(?) j cross join source_node n on n.osm_id=j.value
   where json_extract(tags,'$.railway')='stop' and json_extract(tags,'$.public_transport')='stop_position'
    and json_extract(tags,'$.train')='yes' and coalesce(json_extract(tags,'$.subway'),'')<>'yes'""",raw):
   q=json.loads(T);name=q.get('name:zh') or q.get('name') or ''
   if name.rstrip('站')!=nam.rstrip('站'):continue
   Q=Point(x0,y0)
   for e,X in edges:
    if X.distance(Q)<1e-8:add(e,X.project(Q,normalized=True),[f'osm:node:{n}'],0)
 if not res or st in ('SZQ','DAQ','RTQ'):
  for e,(_,geom) in es:
   if K[e][2]<9 or geom.distance(center)*sx>520:continue
   if tags(e).get('service') in ('crossover','spur'):continue
   valid=[]
   for f in ([i/36 for i in range(1,36)] if st=='SZQ' else (.16,.26,.36,.46,.56,.66,.76,.86)):
    t=geom.interpolate(f,normalized=True)
    if math.hypot((t.x-x)*sx,(t.y-y)*111195)>600:continue
    if v:=feet(st,e,f):valid.append((f,v))
   if len(valid)>=3 and (st!='SZQ' or (valid[-1][0]-valid[0][0])*K[e][2]>=15):
    f,v=valid[len(valid)//2];add(e,f,v,1)
 # Source-backed stationary point comes ahead of a real face estimate.
 good=sorted(res,key=lambda o:(res[o][0],gs(o[0])[1].interpolate(o[2],normalized=True).distance(center),o))
 print(st,nam,len(good),'ports',flush=True)
 return {a:res[a][1] for a in good[:24]}
@functools.lru_cache(None)
def ways(a,z):
 B=ports(z); O=ports(a); out=[]
 for l in O:
  Q,_=follow(K,c.graph.adjacency,c.search.turn,l,tuple(B))
  for r,(length,L) in Q.items():
   M=c.search.validate([L])
   if M and 0<length<200000:out.append((l,r,tuple(M)))
 return out


q=[]
targets={}
for f in ('formal-1203-crossing-quarantine.json','formal-1203-crossing-quarantine-dependent.json'):
 for r in json.loads((P/f).read_text('utf8'))['runs']:
  if any(z[0]=='osm:node:13748926176' for z in r['proof']) and all(z[0]=='osm:node:13748926176' for z in r['proof']):targets[r['run']]=r['code']
assert len(targets)==40
for code in sorted(set(targets.values()),key=lambda x: (x not in ('C7011','C7029','C7077'),x)):
 for rid,day in b.execute("select id,day from run where code=? and day in ('2026-12-03','2026-12-18') and corridor is null and record='dated_plan'",(code,)):
  ss=g['calls'](b,rid); O=[];found=[]
  for a,z in itertools.pairwise(ss):
   V=[L for _,__,L in ways(a[1],z[1]) if 0<travel(c,L,code)<=z[3]-a[4]]
   O.append(V);found.append([a[1],z[1],len(V)])
  h=dp(O,c.search.compatible,lambda i,p:0) if all(O) else {'status':'missing','frontier':[len(x) for x in O]}
  h.pop('best_endings',None); W=h.get('paths')
  if W:
   Z=c.search.validate(W);assert Z and len({q[0] for q in Z})==len(Z)
   def stoppp(p,j):return tuple(p[j][0][:3]) if j<len(p) else (*p[-1][-1][:2],p[-1][-1][3])
   h['contacts']=[ports(x[1])[stoppp(W,j)] for j,x in enumerate(ss)]
  q.append(dict(id=rid,day=day,code=code,legs=found,**h))
  (P/'R207-guangzhou-east-full-terminal-v2.json').write_text(json.dumps(dict(graph=g['graph_sig'](),rows=q,formal_writes=0),separators=(',',':')),encoding='utf8')
  print(code,day,found,h['status'],h.get('frontier'),h.get('total'),flush=True)
(P/'R207-guangzhou-east-full-terminal-v2.json').write_text(json.dumps(dict(graph=g['graph_sig'](),rows=q,formal_writes=0),separators=(',',':')),encoding='utf8')
