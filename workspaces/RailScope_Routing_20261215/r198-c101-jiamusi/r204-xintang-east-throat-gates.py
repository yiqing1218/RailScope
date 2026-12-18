"""Move the station seam, not the timetable: Xintang berth plus east throat."""
import collections,itertools,json,runpy
from pathlib import Path
P=Path(__file__).resolve().parent;g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,contact,travel,canon
from throat import load_region
from directed_port_witnesses import directed_port_witnesses as follow
from functools import lru_cache
b=g['opened'](g['BASE']);m=g['opened'](g['CAN']);c=g['Scoped'](m,b,())
load_region(c,(113.45,23.015,113.81,23.27))
gs,_=sources(m)
@lru_cache(None)
def legal(e):
 row=g['one'](m,'select o.tags from entity n join source_object o on n.source_ref=o.ref where n.id=?',(e,))
 t=json.loads(row[0]) if row else {}
 return t.get('railway')=='rail' and t.get('railway:traffic_mode')!='freight' and t.get('usage')!='freight' and t.get('service') not in ('yard','spur') and t.get('passenger')!='no' and t.get('access') not in ('no','private')
K={e:v for e,v in c.graph.edges.items() if legal(e)}
@lru_cache(None)
def read(j):
 es=g['one'](b,'select edges from leg where id=?',(j,))[0]
 L=tuple(tuple(x) for x in json.loads(es) if abs(x[2]-x[3])>1e-8)
 for e,*_ in L:c.edge(e)
 return L
def endpoints(P):
 return tuple(P[0][:3]),(*P[-1][:2],P[-1][3])
def cuts(L,arr):
 meters=0; ls=[]; bins=iter((450,1000,2300,4400,7200,11000,16000))
 threshold=next(bins)
 for j in (range(len(L)-1,-1,-1) if arr else range(len(L))):
  e,d,f,t=L[j]
  if e not in c.graph.edges:break
  seg=c.graph.edges[e][2]*abs(t-f)
  while threshold<meters+seg:
   x=t+(f-t)*(threshold-meters)/seg if arr else f+(t-f)*(threshold-meters)/seg
   if e in K:
    path=(L[:j]+((e,d,f,x),)) if arr else (((e,d,x,t),)+L[j+1:])
    if c.search.validate([path]):
     ls.append(((e,d,x),path,threshold))
   threshold=next(bins,1e9)
  meters+=seg
  if threshold>=1e9:break
 return tuple(ls)
@lru_cache(None)
def touch(st,e,f):return bool(contact(m,gs,st,e,f)['positive'])
@lru_cache(None)
def splice(old,berth,arr,cls,earliest):
 results={}
 for p,part,distance in cuts(old,arr):
  o,z=(p,berth) if arr else (berth,p)
  F,k=follow(K,c.graph.adjacency,c.search.turn,o,[z])
  if z not in F:continue
  B=F[z][1]
  L=c.search.validate([part,B] if arr else [B,part])
  if not L:continue
  sec=travel(c,L,cls)
  if 0<sec<=earliest:results[canon(L)]=dict(path=tuple(L),anchor=p,offset=distance,seconds=sec)
 return tuple(results.values())
S=json.loads((P/'R204-guangzhou-east-xintang-witnesses.json').read_text('utf8'))
assert S['summary']['graph']==g['graph_sig']()
report=[]; calls=collections.Counter(); root=collections.Counter()
def first_failure(X):
 seen=set();last=None
 issue=[]
 for i,L in enumerate(X):
  for j,k in enumerate(L):
   e,d,a,z=k
   rule=c.graph.edges.get(e)
   if not rule or not rule[4 if d else 5]:
    issue.append((i,j,'edge_gate',gs(e)[0],c.edge(e) if not rule else 'direction'))
   elif last and not c.search.compatible(last,k):
    issue.append((i,j,'turn_gate',gs(last[0])[0],gs(e)[0]))
   elif k[:2] in seen and (not last or last[:2]!=k[:2]):
    issue.append((i,j,'repeat_gate',gs(e)[0],None))
   seen.add(k[:2]);last=k
 return tuple(issue)
for q in S['rows']:
 if len(q['holds'])!=1:continue
 r=q['run']; ss=g['calls'](b,r)
 rows=b.execute("select distinct start,end,leg from quarantine_crossing_motion_v1 where run=? and stationary=0 order by start,end",(r,)).fetchall()
 L=[read(j) for a,z,j in rows]; possible={}; misses=collections.Counter()
 for o in q['local']:
  i=o['index'];p=o['pair']
  j=i+1 if p[1]=='XWQ' else i-1
  if j<0 or j>=len(L):continue
  ext=(ss[j][1],ss[j+1][1]);arr=p[0]=='XWQ'
  if (ext[1] if arr else ext[0])!='XWQ':continue
  minsec=ss[j+1][3]-ss[j][4]
  for cand in o['candidate_paths']:
   A=tuple(tuple(x) for x in cand['path'])
   if (arr and not cand['right']) or (not arr and not cand['left']):continue
   a,z=endpoints(A);berth=a if arr else z
   for alt in splice(L[j],berth,arr,q['code'][0],minsec):
    X=L[:];X[i]=A;X[j]=alt['path']
    bad=first_failure(X)
    if bad:
     for s0 in bad:misses[s0]+=1
     root.update(set((s0[2],s0[3],s0[4]) for s0 in bad))
     continue
    assert c.search.validate(X),q['code']
    port=[endpoints(k)[0] for k in X]+[endpoints(X[-1])[1]]
    contacts=[bool(touch(s[1],t[0],t[2])) for s,t in zip(ss,port)]
    for k,(s,t) in enumerate(zip(ss,port)):
     if not contacts[k]:calls[s[1]]+=1
    possible[tuple(canon(p) for p in X)]=dict(candidate=X,contacts=contacts,new_edges=[i,j],offset=alt['offset'],anchor=alt['anchor'])
 cases=list(possible.values())
 h=min((sum(not p for p in x['contacts']) for x in cases),default=None)
 report.append(dict(id=r,code=q['code'],whole_candidates=len(cases),min_contact_holds=h,best=[x for x in cases if sum(not p for p in x['contacts'])==h][:3],misses=[(x,n) for x,n in misses.most_common()]))
 print(q['code'],len(cases),h,misses.most_common(3),flush=True)
out=dict(graph=g['graph_sig'](),runs=len(report),whole=sum(q['whole_candidates']>0 for q in report),all_passenger_faces=sum(q['min_contact_holds']==0 for q in report),pending_contacts=calls.most_common(),residual_gate_counts=root.most_common(25))
with (P/'R204-xintang-east-throat-gates.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(summary=out,rows=report))+'\n')
print(g['js'](out),flush=True)
