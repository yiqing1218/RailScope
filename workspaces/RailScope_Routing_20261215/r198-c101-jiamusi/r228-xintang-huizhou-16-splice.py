import collections, functools, itertools, json, runpy
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,contact,canon
from throat import load_region
from directed_port_witnesses import directed_port_witnesses as follow
b=g['opened'](g['BASE']);m=g['opened'](g['CAN']);gs,_=sources(m)
F=g['rd'](P/'R228-xintang-huizhou-axis-route-full.json')
G=g['rd'](P/'R222-xintang-guangshan-field-corridors-v4.json');assert G['graph']==F['graph'] and F['route_only_not_positive_all_passenger_gate']
D=g['rd'](P/'R206-133-individual-gates.json')
assert F['graph']==g['graph_sig']()
guard=set(G['guarded_fields'])|set(G['guarded_same_way_approach'])
c=g['Scoped'](m,b,guard)
load_region(c,(113.02,22.55,114.76,23.74))
@functools.cache
def tags(e):
 z=g['one'](m,'select tags from source_object where ref=?',(gs(e)[0],))
 return json.loads(z[0]) if z else {}
K={}
for e,v in c.graph.edges.items():
 t=tags(e)
 if t.get('railway')=='rail' and t.get('railway:traffic_mode')!='freight' and t.get('usage')!='freight' and t.get('passenger')!='no' and (t.get('service') not in ('yard','spur') or e in guard) and t.get('access') not in ('no','private'):
  K[e]=v
def prm(L,arr):
 if arr:return (*L[-1][:2],L[-1][3])
 return tuple(L[0][:3])
def load(L):
 for p in L:
  if c.edge(p[0]):return False
 return True
def seconds(L):
 T=0
 for e,d,a,z in L:
  n=c.graph.edges[e];s=tags(e); role=s.get('service')
  cap=60 if role in ('yard','siding','crossover') else 250 if n[3]=='high_speed' else 120
  if role not in ('yard','siding','crossover') and str(s.get('maxspeed',''))=='140':cap=140
  T+=3.6*n[2]*abs(a-z)/min(cap,c.cap.get(e) or cap)
 return round(T,3)
@functools.cache
def good(st,e,f):return list(contact(m,gs,st,e,f)['positive'])
@functools.cache
def cuts(L,arr):
 n=0;deltas=iter((450,1000,2100,4000,7000,10000,14000,18000));target=next(deltas)
 out=[]
 for j in (range(len(L)-1,-1,-1) if arr else range(len(L))):
  e,d,a,z=L[j]
  if c.edge(e):break
  ds=c.graph.edges[e][2]*abs(z-a)
  while target<n+ds:
   t=z-(z-a)*(target-n)/ds if arr else a+(z-a)*(target-n)/ds
   if e in K:
    part=L[:j]+((e,d,a,t),) if arr else ((e,d,t,z),)+L[j+1:]
    if load(part) and c.search.validate([part]):out.append(((e,d,t),part,target))
   target=next(deltas,float('inf'))
  n+=ds
  if target==float('inf'):break
 return tuple(out)
@functools.cache
def path(a,z):
 if a==z:return ()
 f,_=follow(K,c.graph.adjacency,c.search.turn,a,(z,))
 return f[z][1] if z in f else None
@functools.cache
def splice(L,p,arr,budget):
 if prm(L,arr)==p and load(L) and c.search.validate([L]) and seconds(L)<=budget:return L
 for a,f,n in cuts(L,arr):
  w=path(a,p) if arr else path(p,a)
  if w is None:continue
  Z=c.search.validate([f,w] if arr else [w,f]) if w else f
  if Z and 0<seconds(Z)<=budget:return tuple(Z)
 return None
B={tuple(q['chain']):q['examples'] for q in F['rows'] if q['examples']};assert all(len(v)==100 for v in B.values())
rows=[]
expected=0
for w in D['rows']:
 r=w['run'];v=g['run'](b,r)
 if v[7]:continue
 S=g['calls'](b,r);st=[s[1] for s in S]
 hits=[(i,tuple(st[i:i+3])) for i in range(len(st)-2) if tuple(st[i:i+3]) in B]
 if not hits:continue
 expected+=1
 assert len(hits)==1
 i,h=hits[0]
 raw=b.execute('select distinct q.start,q.end,q.leg,l.origin,l.destination,l.edges from quarantine_crossing_motion_v1 q join leg l on l.id=q.leg where q.run=? and q.stationary=0 order by q.start,q.end',(r,)).fetchall()
 assert len(raw)==len(st)-1 and all((a,z,u,t)==(a0[4],a1[3],a0[1],a1[1]) for (a,z,j,u,t,l),a0,a1 in zip(raw,S,S[1:]))
 L=[tuple(tuple(e) for e in json.loads(x[-1]) if abs(e[3]-e[2])>1e-8) for x in raw]
 limits=[z-a for a,z,*_ in raw]
 cand=[];hold=collections.Counter()
 for q in B[h]:
  U,V=tuple(tuple(tuple(e) for e in p) for p in q['legs'])
  assert prm(U,True)==prm(V,False) and load(U) and load(V) and c.search.validate([U,V])
  if seconds(U)>limits[i] or seconds(V)>limits[i+1]:hold['local_time']+=1;continue
  C=[*L]; C[i:i+2]=[U,V]; mods=[i,i+1]
  a,z=prm(U,False),prm(V,True)
  if i:
   C[i-1]=splice(L[i-1],a,True,limits[i-1]);mods.insert(0,i-1)
   if C[i-1] is None:hold['no_inbound_neighbor']+=1
  if i+2<len(L):
   C[i+2]=splice(L[i+2],z,False,limits[i+2]);mods.append(i+2)
   if C[i+2] is None:hold['no_outbound_neighbor']+=1
  if None in C:continue
  graph=load(itertools.chain.from_iterable(C)) and bool(c.search.validate(C))
  if not graph:hold['other_whole_graph']+=1
  pp=[prm(j,False) for j in C]+[prm(C[-1],True)]
  face=[good(s,e,f) for s,(e,d,f) in zip(st,pp)]
  T=[seconds(p) if load(p) else None for p in C]
  bad_time=[k for k,(a,z) in enumerate(zip(T,limits)) if a is None or a>z]
  if bad_time:hold['whole_time']+=1
  if not all(face):hold['other_boarding_face']+=1
  face=[[] if st0=='HUA' else f for st0,f in zip(st,face)]
  cand.append(dict(signature=g['h']([U,V])[:20],graph=graph,times=T,limit=limits,bad_time=bad_time,hold_faces=[s for s,f in zip(st,face) if not f],HUA_axis_support=q['support'][h.index('HUA')],required_overlay=sorted({e for p in C for e,*_ in p if e in guard}),mods=[(j,raw[j][2],C[j]) for j in mods]))
 E=[]
 for row in w['samples_date_index']:
  if row[0]!='2026-12-18' or row[2]!='same_stations_and_clock':continue
  assert g['calls'](b,row[1])==S
  E.append(dict(day=row[0],run=row[1],corridor=g['run'](b,row[1])[7]))
 best=min(cand,key=lambda q:(not q['graph'],len(q['bad_time']),len(q['hold_faces']),sum(x or 0 for x in q['times'])),default=None)
 Q=dict(code=w['code'],run=r,chain=h,local_timetable=len(B[h])-hold['local_time'],same_exact_day=E,counts=dict(hold),neighborhood_joins=len(cand),best=best)
 rows.append(Q)
 print(w['code'],Q['local_timetable'],Q['neighborhood_joins'],dict(hold),bool(best and best['graph']),flush=True)
assert expected==16,expected
target=P/'R228-xintang-huizhou-16-splice.json'
with target.open('x',encoding='utf8') as f:
 f.write(g['js'](dict(graph=F['graph'],formal_writes=0,route_only_at_hua=True,rows=rows))+'\n')
