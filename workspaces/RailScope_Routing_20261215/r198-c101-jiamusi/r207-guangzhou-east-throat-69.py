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
load_region(c,(112.90,22.55,114.30,23.55))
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

root='osm:node:13748926176'
sets={}
for f in ('formal-1203-crossing-quarantine.json','formal-1203-crossing-quarantine-dependent.json'):
 for z in json.loads((P/f).read_text('utf8'))['runs']:
  if any(k[0]==root for k in z['proof']):sets[z['run']]=z
assert len(sets)==69
gates=collections.Counter()
known=[('GZQ','GGQ'),('GZQ','XWQ')]
witness={}
for a,z in known:
 W=ways(a,z); print('WIT',a,z,len(W),flush=True)
 witness[f'{a}/{z}']=[dict(paths=v,ports=[u,p],source_ports=[ports(a)[u],ports(z)[p]],seconds=travel(c,v,'G')) for u,p,v in W]
def at(st,pp):
 e,d,f=pp
 t=g['one'](m,'select node_ids from source_way where osm_id=?',(int(gs(e)[0].split(':')[-1]),))
 if t:
  x,y=gs(e)[1].interpolate(f,normalized=True).coords[0]
  for n,tag,xx,yy in m.execute("select osm_id,tags,longitude,latitude from json_each(?) j join source_node n on n.osm_id=j.value where longitude between ? and ? and latitude between ? and ?",(t[0],x-1e-8,x+1e-8,y-1e-8,y+1e-8)):
   z=json.loads(tag);nam=g['one'](b,'select name from station where id=?',(st,))[0]
   if z.get('railway')=='stop' and z.get('train')=='yes' and z.get('subway')!='yes' and (z.get('name:zh') or z.get('name') or '').rstrip('站')==nam.rstrip('站'):
    return [f'osm:node:{n}']
 return feet(st,e,f)
report=[]
for rid,z in sorted(sets.items()):
 code=z['code'];ss=g['calls'](b,rid)
 old=b.execute('select distinct start,end,leg from quarantine_crossing_motion_v1 where run=? and stationary=0 order by start,end',(rid,)).fetchall()
 if len(old)!=len(ss)-1:report.append(dict(run=rid,code=code,status='archive_gap'));continue
 op=[];changed=[];bad=[]; alternatives=0; pair0=[];failed=[]
 for i,((a,b0),tim) in enumerate(zip(itertools.pairwise(ss),old,strict=True)):
  assert tim[:2]==(a[4],b0[3])
  l=g['one'](b,'select origin,destination,edges from leg where id=?',(tim[-1],))
  assert l[:2]==(a[1],b0[1]);L=tuple(tuple(t) for t in json.loads(l[2]))
  w=g['one'](b,'select code from run where id=?',(rid,))[0]
  for e,*_ in L:c.edge(e)
  Z=[]; val=c.search.validate([L])
  if val:Z=[tuple(val)]
  else:
   bad.append([i,a[1],b0[1]])
   V=witness.get(f'{a[1]}/{b0[1]}',[])
   Z=[tuple(y['paths']) for y in V if 0<travel(c,y['paths'],w)<=b0[3]-a[4]]
   if V:pair0.append([i,a[1],b0[1],len(Z)])
   if Z:changed.append(i)
   else:failed.append(i)
  op.append(Z)
 if failed:out={'status':'missing_other_legs'}
 else:out=dp(op,c.search.compatible,lambda i,v:int(not at(ss[i][1],tuple(v[0][:3])))+int(not at(ss[i+1][1],(*v[-1][:2],v[-1][3]))))
 paths=out.get('paths',());hold=[]
 if paths:
  A=c.search.validate(paths);assert A and len(A)==len({q[0] for q in A})
  for i,v in enumerate(ss):
   ports0=({tuple(paths[i][0][:3])} if i<len(paths) else set())|({(*paths[i-1][-1][:2],paths[i-1][-1][3])} if i else set())
   if any(not at(v[1],t) for t in ports0):hold.append([i,v[1],[[gs(t[0])[0],t[1],t[2],at(v[1],t)] for t in ports0]])
 res=dict(run=rid,code=code,status=out['status'],checked_local=pair0,blocked=bad,unchanged_sides_proven=bool(paths),contact_holds=hold,total=out.get('total',0))
 if paths and (not hold or code in ('C7011','D7334','C7029','C7077')):res['paths']=paths
 report.append(res)
 print(code,res['status'],pair0,failed,hold,flush=True)
 summary=dict(graph=g['graph_sig'](),root=root,eligible=69,pairs={k:len(v) for k,v in witness.items()},status=dict(collections.Counter(q['status'] for q in report)),rows=report,independent=True,formal_writes=0)
 (P/'R207-guangzhou-east-throat-69.json').write_text(json.dumps(summary,separators=(',',':')),encoding='utf8')
(P/'R207-guangzhou-east-throat-69-witnesses.json').write_text(json.dumps(witness,separators=(',',':')),encoding='utf8')
