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
load_region(c,(113.15,22.80,116.55,24.52))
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
 if not res:
  for e,(_,geom) in es:
   if K[e][2]<36 or geom.distance(center)*sx>520:continue
   if tags(e).get('service') in ('crossover','spur'):continue
   valid=[]
   for f in (.16,.26,.36,.46,.56,.66,.76,.86):
    t=geom.interpolate(f,normalized=True)
    if math.hypot((t.x-x)*sx,(t.y-y)*111195)>600:continue
    if v:=feet(st,e,f):valid.append((f,v))
   if len(valid)>=3:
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
codes=tuple(os.getenv('RS_EAST_CODES','D7334,G8462,G8470,G8468,G8480').split(','))
rids=b.execute('select id,day,code from run where record=? and day in (?,?) and corridor is null and code in ('+','.join('?' for _ in codes)+') order by code,day',('dated_plan','2026-12-03','2026-12-18',*codes)).fetchall()
rank=[]
for r,d,code in rids:
 ss=g['calls'](b,r); opts=[]; blocked=[]
 for i,(a,z) in enumerate(itertools.pairwise(ss)):
  L=[]
  for u,v,M in ways(a[1],z[1]):
   t=travel(c,M,code)
   if a[4] is not None and z[3] is not None and 0<t<=z[3]-a[4]:L.append(M)
  if not L:blocked.append([i,a[1],z[1],len(ports(a[1])),len(ports(z[1]))])
  opts.append(L)
 if not blocked:
  out=dp(opts,c.search.compatible,lambda i,p:0)
  H=out.get('paths',())
  if H and not c.search.validate(H):out={'status':'final_gate','total':0}
  elif H:
   ep=[tuple(L[0][:3]) for L in H]+[(*H[-1][-1][:2],H[-1][-1][3])]
   out['contacts']=[ports(s[1])[o] for s,o in zip(ss,ep)]
   out['lower_seconds']=[travel(c,M,code) for M in H]
  out.pop('best_endings',None)
 else:out={'status':'missing_legs','total':0}
 row=dict(run=r,code=code,date=d,blocked=blocked,option_counts=list(map(len,opts)),**out)
 rank.append(row)
 print('RUN',code,d,row['status'],row.get('total'),blocked,flush=True)
with (P/'R206-guangzhou-station-transfers.json').open('x',encoding='utf8') as f:
 f.write(g['js'](dict(rows=rank,graph=g['graph_sig'](),formal_writes=0,cap_per_station=24))+'\n')
