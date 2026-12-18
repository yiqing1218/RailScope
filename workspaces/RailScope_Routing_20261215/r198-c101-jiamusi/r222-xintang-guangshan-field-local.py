"""Three-station directed witness for Guangzhou East–Xintang Guangshan field–Huizhou North."""
import collections,functools,itertools,json,math,runpy
from pathlib import Path
from shapely.geometry import Point
p=Path(__file__).resolve().parent
g=runpy.run_path(str(p/'apply-dated-reuse.py'))
from frontier_exact import sources,contact,rail_rows,travel
from throat import load_region,xy_of
from directed_port_witnesses import directed_port_witnesses as follow
b=g['opened'](g['BASE']); b.execute('PRAGMA busy_timeout=15000'); m=g['opened'](g['CAN']); gs,_=sources(m)
X='XWQ'; W='GGQ'; H='HUA'
guards={
 '065d8470-d736-5c2e-819e-74f5017b2b5c':('osm:way:1308560295','osm:way:1308560290'),
 'dbe58602-ec68-5a29-af9f-b94225485e9a':('osm:way:1308560289','osm:way:1308560290'),
 'e4767dd6-3242-5437-8c8b-11775d6df4f9':('osm:way:1308560299','osm:way:1308560298'),
 '30430a65-5c43-5410-9f3d-18b4454f6f2e':('osm:way:1308560302','osm:way:1308560298'),
}
draft={}
for id,(source,face) in guards.items():
 assert gs(id)[0]==source
 feas=[]
 for f in [.24,.30,.36,.42,.48,.54,.60,.66,.72]:
  v=contact(m,gs,X,id,f)
  if face in v['positive']:feas.append((f,face))
 if len(feas)>=3: draft[id]=feas[len(feas)//2]
print('Guarded Guangshan confirmed faces:',draft,flush=True)
approach={id for id in ('9698d01e-5e37-5078-9ff1-a414c7415370','c65d5b99-4f19-56f3-bd40-24beb902dedf') if '30430a65-5c43-5410-9f3d-18b4454f6f2e' in draft and gs(id)[0]=='osm:way:1308560302'}
if 'dbe58602-ec68-5a29-af9f-b94225485e9a' in draft:
 for eid,w in {'90ec5916-782a-5c74-a30a-9c00df2165a1':'osm:way:1308560300','1bde3330-4119-51b8-841c-ae61f95fae15':'osm:way:1308560289','e74a759c-299c-5528-9dcc-f55bc10b2548':'osm:way:1308560289','79380d31-3058-593e-9cea-81df27edcbc3':'osm:way:1308560289'}.items():
  assert gs(eid)[0]==w; approach.add(eid)
c=g['Scoped'](m,b,set(draft)|approach)
east=(H,"ZCA","LVA","BOA","KNA"); loc=[xy_of(b,h) for h in (W,X,*east)]; print(dict(zip((W,X,H),loc)),flush=True)
load_region(c,(min(a[0] for a in loc)-.04,min(a[1] for a in loc)-.15,max(a[0] for a in loc)+.07,max(a[1] for a in loc)+.15))
@functools.cache
def tags(id):
 raw=g['one'](m,'select tags from source_object where ref=?',(gs(id)[0],))
 return json.loads(raw[0]) if raw else {}
K={i:t for i,t in c.graph.edges.items() if tags(i).get('railway')=='rail' and tags(i).get('passenger')!='no'
   and tags(i).get('usage')!='freight' and (tags(i).get('service')!='yard' or i in draft or i in approach)}
@functools.cache
def ports(st):
 d={}
 if st==X:
  for e,(f,face) in draft.items():
   if e in K:
    for direction in True,False:
     if K[e][4 if direction else 5]:d[(e,direction,f)]=[face]
  return d
 x,y=xy_of(b,st);mid=Point(x,y); sx=111195*math.cos(math.radians(y))
 for e,_ in rail_rows(m,(x-.011,y-.011,x+.011,y+.011)):
  if e not in K or K[e][2]<30 or tags(e).get('service') in ('crossover','spur','yard'):continue
  geom=gs(e)[1]; pos=[]
  for f in (.16,.26,.36,.46,.56,.66,.76,.86):
   q=geom.interpolate(f,normalized=True)
   if math.hypot((q.x-x)*sx,(q.y-y)*111195)>550:continue
   v=contact(m,gs,st,e,f)['positive']
   if v:pos.append((f,v))
  if len(pos)>=3:
   f,v=pos[len(pos)//2]
   for direction in True,False:
    if K[e][4 if direction else 5]:d[(e,direction,f)]=v
 out=sorted(d,key=lambda x:gs(x[0])[1].interpolate(x[2],normalized=True).distance(mid))
 print('station',st,'ports',len(out),flush=True)
 return {x:d[x] for x in out[:24]}
def links(st,z):
 got=[]
 O,D=ports(st),ports(z)
 for q in O:
  result,_=follow(K,c.graph.adjacency,c.search.turn,q,tuple(D))
  for target,(m0,L) in result.items():
   if m0>125000:continue
   path=c.search.validate([L])
   if path:got.append((q,target,m0,path))
 return got
rank=[]
for chain in (m for e in east for m in ((W,X,e),(e,X,W))):
 a,x,b0=chain;l,r=links(a,x),links(x,b0)
 joined=[]
 for f,t,met,L in l:
  for f2,t2,ni,R in r:
   if t!=f2:continue
   G=c.search.validate([L,R])
   if G:joined.append(dict(entry=f,stop=t,exit=t2,distance_m=met+ni,edges=[L,R],
                           faces=[ports(a)[f],ports(x)[t],ports(b0)[t2]],
                           lower_bounds=[travel(c,L,'G3062'),travel(c,R,'G3062')]))
 print(chain,len(l),len(r),len(joined),flush=True)
 rank.append(dict(chain=chain,left=len(l),right=len(r),joined=sorted(joined,key=lambda x:x['distance_m'])[:16]))
target=p/'R222-xintang-guangshan-field-corridors-v4.json'
with target.open('x',encoding='utf8') as fo: fo.write(g['js'](dict(read_only=True,graph=g['graph_sig'](),guarded_fields=draft,guarded_same_way_approach=sorted(approach),rows=rank)))
