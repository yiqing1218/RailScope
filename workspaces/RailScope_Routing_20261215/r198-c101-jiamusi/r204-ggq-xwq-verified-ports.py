"""Search Guangzhou East <-> Guangzhou Xintang using mapped platform faces, not bad cuts."""
import collections,itertools,json,runpy,sys
from pathlib import Path
from functools import lru_cache
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,contact,travel,dp,canon
from throat import load_region
from directed_port_witnesses import directed_port_witnesses as follow
b=g['opened'](g['BASE']); m=g['opened'](g['CAN'])
source=json.loads((P/'R204-crossing-repair-queue.json').read_text('utf8'))
assert source['summary']['graph']==g['graph_sig']()
a,z='GGQ','XWQ'
pairs=((a,z),(z,a))
previous_passenger_faces=(P.parent/'r140-guangzhou-passenger'/'faces-national.json')
F=json.loads(previous_passenger_faces.read_text('utf8'))['faces']
c=g['Scoped'](m,b,())
load_region(c,(113.245,23.07,113.655,23.245))
gs,_=sources(m)
@lru_cache(None)
def own(e):
 row=g['one'](m,'select o.tags from entity n join source_object o on n.source_ref=o.ref where n.id=?',(e,))
 t=json.loads(row[0]) if row else {}
 return all((t.get('railway')=='rail',t.get('railway:traffic_mode')!='freight',t.get('usage')!='freight',t.get('service') not in ('yard','spur'),t.get('passenger')!='no',t.get('access') not in ('no','private')))
K={e:v for e,v in c.graph.edges.items() if own(e)}
ports={s:{(q['edge'],d,q['frac']):q for q in F[s] for d in (True,False) if q['edge'] in K and K[q['edge']][4 if d else 5]} for s in (a,z)}
for s,ps in ports.items():
 for e,d,f in tuple(ps):
  if not contact(m,gs,s,e,f)['positive']:del ps[e,d,f]
 print(s,'verified platform port count',len(ps),flush=True)
candidates={}; examined=0
for a,z in pairs:
 opt={}
 for o in ports[a]:
  paths,k=follow(K,c.graph.adjacency,c.search.turn,o,ports[z])
  examined+=k
  for t,(meters,path) in paths.items():
   if meters>45000 or not (a=='GGQ' or z=='GGQ'):continue
   V=c.search.validate([path])
   if not V or tuple(V[0][:3])!=o or (*V[-1][:2],V[-1][3])!=t:continue
   opt[canon(V)]=tuple(V)
 candidates[a,z]=list(opt.values())
 print(a,z,'distinct directed target pairs',len(opt),flush=True)
@lru_cache(None)
def read(id):
 A,Z,E=g['one'](b,'select origin,destination,edges from leg where id=?',(id,))
 L=tuple(tuple(x) for x in json.loads(E) if abs(x[2]-x[3])>1e-8)
 for e,*_ in L:c.edge(e)
 return (A,Z,L)
@lru_cache(None)
def minimum(P,cls):return travel(c,P,cls)
result=[]
for q in source['rows']:
 r=q['run'];v=g['run'](b,r);ss=g['calls'](b,r)
 legs=b.execute("select distinct start,end,leg from quarantine_crossing_motion_v1 where run=? and stationary=0 order by start,end",(r,)).fetchall()
 if len(legs)!=len(ss)-1:continue
 relevant=[i for i in q['hold_indexes'] if (ss[i][1],ss[i+1][1]) in candidates]
 if not relevant:continue
 intervals=[]
 for i in relevant:
  u,t,j=legs[i]; x,y,_=read(j)
  assert (ss[i][4],ss[i+1][3],ss[i][1],ss[i+1][1])==(u,t,x,y)
  pref=read(legs[i-1][2])[2] if i else None
  suffix=read(legs[i+1][2])[2] if i+1<len(legs) else None
  seq=[]
  for v0 in candidates[x,y]:
   sec=minimum(v0,v[1][0])
   if not 0<sec<=t-u:continue
   left=(not pref or c.search.compatible(pref[-1],v0[0]))
   right=(not suffix or c.search.compatible(v0[-1],suffix[0]))
   seq.append(dict(path=v0,seconds=sec,left=left,right=right))
  opt=[d for d in seq if d['left'] and d['right']]
  intervals.append(dict(index=i,pair=[x,y],seconds=t-u,options=len(seq),matching_both_legacy_ports=len(opt),candidate_paths=seq))
 solved={o['index'] for o in intervals if o['matching_both_legacy_ports']}
 actual=[]
 if solved and solved==set(q['hold_indexes']):
  O={o['index']:[v['path'] for v in o['candidate_paths'] if v['left'] and v['right']] for o in intervals}
  bank=[O.get(i,[read(j)[2]]) for i,(_,__,j) in enumerate(legs)]
  chain=dp(bank,c.search.compatible,lambda i,p:0)
  L=chain.get('paths',())
  if L and c.search.validate(L):
   p=[(t[0][0],t[0][2]) for t in L]+[(L[-1][-1][0],L[-1][-1][3])]
   actual=[bool(contact(m,gs,s[1],e,f)['positive']) for s,(e,f) in zip(ss,p)]
 result.append(dict(run=r,code=v[1],representative=q['route_key'],holds=q['hold_indexes'],local=intervals,whole_contacts=actual))
 cover=bool(actual) and all(actual)
 print(v[1],[(o['index'],o['options'],o['matching_both_legacy_ports']) for o in intervals],cover,flush=True)
sum0=dict(graph=g['graph_sig'](),pairs={x+'>'+y:len(candidates[x,y]) for x,y in pairs},port_counts={s:len(p) for s,p in ports.items()},states_examined=examined,n_runs=len(result),n_local=sum(any(o['options']>0 for o in q['local']) for q in result),n_splice=sum(any(o['matching_both_legacy_ports']>0 for o in q['local']) for q in result),n_whole=sum(bool(q['whole_contacts']) for q in result),n_whole_all_contacts=sum(bool(q['whole_contacts']) and all(q['whole_contacts']) for q in result))
with (P/'R204-guangzhou-east-xintang-witnesses.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(summary=sum0,rows=result))+'\n')
print(g['js'](sum0),flush=True)
