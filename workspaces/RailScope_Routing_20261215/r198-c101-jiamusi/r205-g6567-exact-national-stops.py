"""Repair G6567's two passenger contacts without changing its timetable."""
import collections,json,math,runpy,itertools
from pathlib import Path
from functools import lru_cache
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,contact,travel,canon,rail_rows
from throat import load_region,xy_of
from shapely.geometry import Point
from directed_port_witnesses import directed_port_witnesses as follow
b=g['opened'](g['BASE']);m=g['opened'](g['CAN']);c=g['Scoped'](m,b,())
load_region(c,(113.51,22.285,114.22,23.18))
gs,_=sources(m)
@lru_cache(None)
def owne(e):
 r=g['one'](m,'select o.tags from entity n join source_object o on n.source_ref=o.ref where n.id=?',(e,))
 t=json.loads(r[0]) if r else {}
 return t.get('railway')=='rail' and t.get('railway:traffic_mode')!='freight' and t.get('usage')!='freight' and t.get('service') not in ('yard','spur') and t.get('passenger')!='no' and t.get('access') not in ('no','private')
K={e:v for e,v in c.graph.edges.items() if owne(e)}
def at(e,f):
 p=gs(e)[1].interpolate(f,normalized=True);return p.x,p.y
@lru_cache(None)
def touch(st,e,f):return contact(m,gs,st,e,f)['positive']
def faces(st,anchor):
 x,y=anchor
 out=[];near=tuple(rail_rows(m,(x-.014,y-.012,x+.014,y+.012)))
 for e,w in near:
  if e not in K:continue
  L=gs(e)[1]
  if K[e][2]<34: continue
  seq=sorted(set([.2,.35,.5,.65,.8]+[.1+.8*k/20 for k in range(21)]))
  hits=[]
  for f in seq:
   xx,yy=at(e,f)
   if abs(xx-x)>.011 or abs(yy-y)>.01:continue
   a=touch(st,e,f)
   if a:hits.append((f,sorted(a)))
  if len(hits)<3:continue
  for ids, it in itertools.groupby(hits,key=lambda q:q[1]):
   qs=[o[0] for o in it]
   if len(qs)<3 or (qs[-1]-qs[0])*K[e][2]<28:continue
   f=qs[len(qs)//2]
   for d in (True,False):
    if K[e][4 if d else 5]:out.append((e,d,f,ids))
 print(st,len(near),'connected passenger ports',len(out),flush=True)
 return out
def end(L):return (*L[-1][:2],L[-1][3])
def head(L):return tuple(L[0][:3])
Q=json.loads((P/'R204-xintang-east-throat-gates.json').read_text('utf8'))
assert Q['summary']['graph']==g['graph_sig']()
r=next(v for v in Q['rows'] if v['code']=='G6567')
ss=g['calls'](b,r['id']);assert [s[1] for s in ss]==['GGQ','XWQ','DAQ','IOQ','XJA']
def tp(L):return tuple(tuple(k) for k in L)
V=[list(map(tp,w['candidate'])) for w in r['best']]
for p in V:
 for L in p:
  for e,*_ in L:c.edge(e)

def exact_ioq():
 ans=[]
 J=json.loads((P/'R205-shenzhen-north-stop-osm.json').read_text('utf8'))
 srcmap=collections.defaultdict(list)
 for e in K: srcmap[gs(e)[0]].append(e)
 for n in J:
  Q=Point(*n['coords'])
  for way in n['canonical_ways']:
   for e in srcmap[f'osm:way:{way}']:
    G=gs(e)[1];f=G.project(Q,normalized=True)
    if G.distance(Q)>1e-8:continue
    for d in (True,False):
     if K[e][4 if d else 5]: ans.append((e,d,f,['osm:node:'+str(n['node'])]))
 return sorted(ans)
faces_keys={'DAQ':faces('DAQ',xy_of(b,'DAQ')),'IOQ':exact_ioq()}
print('EXACT IOQ',len(faces_keys['IOQ']),[(gs(e)[0],d,a,ref) for e,d,a,ref in faces_keys['IOQ']],flush=True)

F,D=([x[:3] for x in faces_keys[q]] for q in ('DAQ','IOQ'))
seen=0;H=[]
for L in V:
 if not c.search.validate(L):continue
 o=end(L[0])
 Aks,j=follow(K,c.graph.adjacency,c.search.turn,o,F);seen+=j
 for p,(m0,A) in Aks.items():
  tt=travel(c,A,'G')
  if not 0<tt<=ss[2][3]-ss[1][4]:continue
  Bks,j=follow(K,c.graph.adjacency,c.search.turn,p,D);seen+=j
  for q,(m1,B) in Bks.items():
   tu=travel(c,B,'G')
   if not 0<tu<=ss[3][3]-ss[2][4]:continue
   goal=end(L[3])
   Cs,k2=follow(K,c.graph.adjacency,c.search.turn,q,[goal]);seen+=k2
   if goal not in Cs:continue
   m2,T=Cs[goal]
   te=travel(c,T,'G')
   if not 0<te<=ss[4][3]-ss[3][4]:continue
   l=[L[0],A,B,T]
   C=c.search.validate(l)
   if not C:continue
   ports=[head(W) for W in l]+[end(l[-1])]
   contacts=[next((k for e,d,f,k in faces_keys["IOQ"] if (e,d)==t[:2] and abs(f-t[2])<1e-9),[]) if s[1]=="IOQ" else touch(s[1],t[0],t[2]) for s,t in zip(ss,ports)]
   if all(contacts):H.append(dict(paths=l,port_refs=[[gs(t[0])[0],t[1],t[2]] for t in ports],contacts=contacts,meters=[m0,m1,m2],seconds=[tt,tu,te]))
ans={tuple(canon(x) for x in t['paths']):t for t in H}
daykey=r['id'].split(':',2)[-1]
calendar=[]
for d,t,co in b.execute("select day,id,corridor from run where id like ? and record='dated_plan' order by day",('GTFS:%:'+daykey,)):
 z=g['calls'](b,t)
 if [s[1] for s in ss]==[s[1] for s in z]:
  calendar.append((d,t,bool(co),z==ss))
summary=dict(run=r['id'],graph=g['graph_sig'](),candidates=len(ans),searched=seen,calendar=calendar,ports={s:[(gs(e)[0],d,round(f,6),k) for e,d,f,k in b] for s,b in faces_keys.items()})
with (P/'R205-g6567-exact-national-stops.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(summary=summary,candidates=list(ans.values())[:12]))+'\n')
print(g['js'](summary),flush=True)
