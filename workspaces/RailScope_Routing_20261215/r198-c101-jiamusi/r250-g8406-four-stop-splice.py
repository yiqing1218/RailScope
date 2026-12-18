"""G8406: isolate actual missing stop cuts while preserving all untouched signed clips."""
import collections,functools,itertools,json,math
from pathlib import Path
from shapely import Point
P=Path(__file__).resolve().parent
core=P/'r249-zengcheng-boluo-shared-route.py'
n=dict(__file__=str(core));exec(compile(core.read_text('utf-8-sig').split('links=functools.cache')[0],str(core),'exec'),n)
g,b,m,c,gs,K,guard,tag=map(n['ns'].get,('g','b','m','c','gs','K','ports_guard','tags'))
from frontier_exact import contact,rail_rows
from throat import load_region
from directed_port_witnesses import directed_port_witnesses as follow
F=g['rd'](P/'R249-zengcheng-boluo-13-splice.json'); q=next(x for x in F['rows'] if x['code']=='G8406')
W=g['rd'](P/'R250-huilai-shantou-berth-hypotheses.json'); assert F['graph']==W['graph']==g['graph_sig']()
rid=q['run']; S=g['calls'](b,rid); stations=[s[1] for s in S]
raw=b.execute('select distinct q.start,q.end,l.edges from quarantine_crossing_motion_v1 q join leg l on l.id=q.leg where q.run=? and q.stationary=0 order by q.start,q.end',(rid,)).fetchall()
assert len(raw)==len(stations)-1
mod={i:p for i,_,p in q['best']['mods']}
L=[tuple(tuple(a) for a in (mod.get(i) or json.loads(v[2])) if abs(a[-1]-a[-2])>1e-8) for i,v in enumerate(raw)]
lim=[z-a for a,z,_ in raw]
hh={w for h in W['huilai_inferred_pairs'] for w in h['ways']}
ss={p['edge']:p for k,w in W['shantou_axis_only'].items() for p in w if k.startswith('145805') and p['raw_class']=='siding'}
candidates={}; witnesses={}; physical={'LVA','OGQ'}
for s in ('LVA','OGQ','HGA','OTQ'):
 x,y=b.execute('select * from station where id=?',(s,)).fetchone()[3:5];p=Point(x,y)
 D=list(rail_rows(m,(x-.025,y-.025,x+.025,y+.025))); temp={}
 for e,_ in D:
  a=m.execute('select t.source_ref,t.class,k.meters,t.status,k.from_node,k.to_node,k.forward,k.reverse from entity t join edge k using(id) where t.id=?',(e,)).fetchone()
  t=tag(e)
  if a and a[3]=='operating' and t.get('railway')=='rail' and t.get('passenger')!='no' and t.get('railway:traffic_mode')!='freight' and t.get('access') not in ('no','private'):
   temp[e]=a
 verified={}
 for e,(w,k,dist,_,a,z,f,r) in temp.items():
  geo=gs(e)[1]
  if s in physical and k in ('siding','yard') and dist>90 and geo.distance(p)<.006:
   cut=[]
   for u in range(1,31):
    f0=u/31;j=contact(m,gs,s,e,f0)
    if j['positive']:cut.append((f0,j['positive']))
   if len(cut)>2:verified[e]=cut[len(cut)//2]
  elif s=='HGA' and w in hh and dist>650 and geo.distance(p)<.004:verified[e]=(geo.project(p,normalized=True),['geometric_island_only'])
  elif s=='OTQ' and e in ss:verified[e]=(ss[e]['diagnostic_mark'],['open_axis_only'])
 candidates[s]=tuple((e,d,f) for e,(f,_) in verified.items() for d in (True,False) if temp[e][6 if d else 7])
 witnesses[s]=verified
 seeds=set(verified); boundaries={n for e in seeds for n in temp[e][4:6]}
 exact_local=set(seeds)
 for _ in range(2):
  add={e for e,u in temp.items() if u[1]=='yard' and u[2]<400 and boundaries.intersection(u[4:6])}
  exact_local|=add;boundaries|={n for e in add for n in temp[e][4:6]}
 guard.update(exact_local);c.allow.update(exact_local);g['Scoped'].edge.cache_clear();c.edge.cache_clear()
 load_region(c,(x-.025,y-.025,x+.025,y+.025))
 for e,v in c.graph.edges.items():
  if e in temp and (temp[e][1] not in ('yard','spur') or e in exact_local):K[e]=v
basis=P/'r222-xintang-22-same-berth-splice.py'
prefix=basis.read_text('utf-8-sig').split('def prm(L,arr):',1)[1].split('B={tuple',1)[0]
tags=tag
exec(compile('def prm(L,arr):'+prefix,str(basis),'exec'))
opt=[]
for i,s in enumerate(stations):
 p=prm(L[i],False) if i<len(L) else prm(L[-1],True)
 opt.append(candidates.get(s,(p,)))
def exact_lva_exit(a):
 berth='fd1d1435-abcc-5124-b3b2-aa3ae8cf0bb1'
 lead='cea25eb4-8fee-5b51-bc2e-e38c3a1f8126'
 rail='e9286bdf-df5e-5f40-adf2-58d70e117271'
 if a[0]!=berth:return None
 if lead not in K:print('LVA lead absent',c.edge(lead),flush=True);return None
 endpoints=c.graph.edges[berth][:2]; junction=c.graph.edges[lead][0]
 d=endpoints[1]==junction
 if a[1]!=d or endpoints[d]!=junction or c.graph.edges[lead][1]!=c.graph.edges[rail][0]:return None
 i=stations.index('LVA')
 assert L[i][1][:2]==(rail,True)
 route=[(berth,d,a[-1],float(d)),(lead,True,0.,1.)]+list(L[i][1:])
 available=load(route)
 invalid=[(x[0],y[0]) for x,y in zip(route,route[1:]) if x[0] in c.graph.edges and y[0] in c.graph.edges and not c.search.compatible(x,y)]
 print('LVA exact lead',a,available,invalid,flush=True)
 return tuple(route) if available and c.search.validate([route]) else None
layers=[]
for i,(aa,zz) in enumerate(itertools.pairwise(opt)):
 R={}
 for a in aa:
  p=splice(L[i],a,False,lim[i])
  if p is None and stations[i]=="LVA":p=exact_lva_exit(a)
  if p is None:continue
  for z in zz:
   v=splice(p,z,True,lim[i])
   if v and prm(v,False)==a and prm(v,True)==z:R[(a,z)]=v
 layers.append(R);print(stations[i],stations[i+1],len(aa),len(zz),len(R),flush=True)
paths={p:() for p in opt[0]}
for k in layers:
 nex={}
 for (a,z),l in k.items():
  if a in paths and c.search.validate([*paths[a],l]):nex.setdefault(z,(*paths[a],l))
 paths=nex
i=stations.index('LVA'); diagnosis={}; u=lim[i]
for a in opt[i]:
 p=splice(L[i],a,False,u+900)
 diagnosis[str(a)]={}
 for z in opt[i+1]:
  zonly=splice(L[i],z,True,u+900)
  both=splice(p,z,True,u+900) if p else None
  diagnosis[str(a)][str(z)]=(seconds(p) if p else None,seconds(zonly) if zonly else None,seconds(both) if both else None)
print('LVA OGQ planned seconds',u,flush=True)
print('route max time for diagnostic splice',max((x[2] or 0 for v in diagnosis.values() for x in v.values()),default=0),flush=True)
T=P/'R254-g8406-four-stop-splice.json'
g['save'](T,dict(run=rid,isolated=True,hypotheses_only=['HGA','OTQ'],hold_reason='HGA no mapped face; OTQ open axis only',counts_per_leg=[len(k) for k in layers],lva_ogq_counterfactual_seconds=diagnosis,lva_ogq_planned_seconds=u,physical=witnesses,full_route_count=len(paths),paths=list(paths.values())[:3],formal_writes=0))
print('isolated full-route choices',len(paths),flush=True)
