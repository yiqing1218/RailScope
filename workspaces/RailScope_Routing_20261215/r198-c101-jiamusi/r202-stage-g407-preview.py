"""Build a tiny G407 preview on the verified graph; certification is deliberately local."""
import json,math,sqlite3,itertools,runpy
from pathlib import Path
from contextlib import closing
from shapely.ops import substring
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
for n in ('opened','BASE','CAN','graph_sig','one','calls','run','js','Scoped'):globals()[n]=g[n]
from frontier_exact import sources,contact,travel,stops
R='GTFS:20261218:270000G40701'; OLD='GTFS:20261203:270000G40701';D='2026-12-18'
doc=json.loads((P/'R202-bypass-composition.json').read_text('utf8'))
assert doc['graph']==graph_sig()
L=[tuple(tuple(v) for v in p) for p in next(v['unique_course_legs'] for v in doc['rows'] if v['run']==R)]
O=P/'r202-g407-preview-verified'; O.mkdir(exist_ok=False)
def near(a,z):
 return 111195*math.hypot((a[0]-z[0])*math.cos(math.radians((a[1]+z[1])/2)),a[1]-z[1])
with closing(opened(BASE)) as b,closing(opened(CAN)) as g0,sqlite3.connect(O/'research.sqlite') as t:
 gs,_=sources(g0)
 src=one(b,'select * from run where id=?',(R,)); ss=stops(b,R)
 assert src[11] is None
 assert calls(b,R)==calls(b,OLD)
 old=b.execute("select distinct m.start,m.end,l.id,l.profile,l.origin,l.destination,l.edges,l.points from motion m join leg l on l.id=m.leg where m.run=? and stationary=0 order by m.start",(OLD,)).fetchall()
 old_edges=[tuple(tuple(v) for v in json.loads(a[6]) if abs(v[2]-v[3])>1e-8) for a in old]
 qt=Scoped(g0,b,{e for v in old_edges for e,*_ in v})
 assert len(L)==len(old)==len(ss)-1 and not any(qt.edge(e) for p in L for e,*_ in p)
 full=qt.search.validate(L);assert full
 changed=[i for i,a in enumerate(zip(L,old_edges)) if a[0]!=a[1]]
 assert changed==[4] and L[4][0][:3]==old_edges[4][0][:3] and (L[4][-1][0],L[4][-1][1],L[4][-1][3])==(old_edges[4][-1][0],old_edges[4][-1][1],old_edges[4][-1][3])
 loc=[(x[0][0],x[0][2]) for x in L]+[(L[-1][-1][0],L[-1][-1][3])]
 contacts=[bool(contact(g0,gs,s[2],e,f)['positive']) for s,(e,f) in zip(ss,loc)]
 assert contacts[4] and contacts[5]
 for ddl, in b.execute("select sql from sqlite_schema where type='table' and sql is not null and name not like 'sqlite_%'"):
  t.execute(ddl)
 t.execute('pragma foreign_keys=on')
 def put(tab,v):t.execute('insert into '+tab+' values ('+','.join('?'*len(v))+')',v)
 for z in b.execute("select * from meta where key<>'report'"):put('meta',z)
 for k in {s[2] for s in ss}:put('station',one(b,'select * from station where id=?',(k,)))
 put('source',one(b,'select * from source where id=?',(src[10],)))
 ids=[];Gs=[]
 for i,(p,old_leg,(a,z)) in enumerate(zip(L,old,itertools.pairwise(ss))):
  assert (a[2],z[2])==old_leg[4:6] and (a[5],z[4])==old_leg[:2] and 0<travel(qt,p,'G407')<=z[4]-a[5]
  if i not in changed:
   G=json.loads(old_leg[7]);put('leg',old_leg[2:]);leg_id=old_leg[2]
  else:
   G=[];acc=0
   for e,di,u,v in p:
    for xy in substring(gs(e)[1],u,v,normalized=True).coords:
     d=near(G[-1],xy) if G else 0.
     if G and d<1e-5:continue
     acc+=d;G.append([*xy,acc])
   left=json.loads(old[i-1][7])[-1][:2];right=json.loads(old[i+1][7])[0][:2]
   assert near(G[0],left)<.08 and near(G[-1],right)<.08
   # These anchors refer to the exact same edge ID, direction and fraction above.
   G[0][:2]=left;G[-1][:2]=right
   m=0.
   for ii,x0 in enumerate(G):
    if ii:m+=near(G[ii-1],x0)
    x0[2]=m
   leg_id=max(x[2] for x in old)+10
   put('leg',(leg_id,'r202-g407-preview',a[2],z[2],js(p),js(G)))
  ids.append(leg_id);Gs.append(G)
 gaps=[round(near(a[-1],z[0]),5) for a,z in itertools.pairwise(Gs)]
 print('original point joins (m)',gaps,flush=True)
 assert all(near(a[-1],z[0])<.01 for a,z in itertools.pairwise(Gs))
 co='r202-g407-preview-only'
 put('corridor',(co,'mixed',js(full),js(ids),sum(p[-1][2] for p in Gs),'automatic_reference','ISOLATED PREVIEW: 7 OTHER PASSENGER CONTACTS NOT VERIFIED'))
 put('run',(*src[:11],co,'',*src[13:]))
 for z in ss:put('stop',z)
 def add(a,z,leg,kind):
  if z>a:
   for j in range(a//600,(z-1)//600+1):put('motion',(D,j,a,z,R,leg,kind))
 frames=[]
 for i,(a,z) in enumerate(itertools.pairwise(ss)):
  add(a[4],a[5],ids[i],1);add(a[5],z[4],ids[i],0)
  group=Gs[i]
  for q in ((.08,.25,.5,.75,.92) if i in changed else (.5,)):
   s=a[5]+int((z[4]-a[5])*q)
   m=group[-1][2]*(s-a[5])/(z[4]-a[5])
   for u,v in itertools.pairwise(group):
    if m<=v[2]:
     h=(m-u[2])/(v[2]-u[2]);frames.append([s,[u[k]+h*(v[k]-u[k]) for k in (0,1)]]);break
 assert not t.execute('pragma foreign_key_check').fetchone()
 (O/'cases.json').write_text(js([dict(run=R,day=D,corridor=co,stops=[list(s[2:6]) for s in ss],samples=frames,changed_legs=changed,contacts=contacts)]),encoding='utf8')
 print(js(dict(run=R,changed=changed,frames=len(frames),contacts=contacts)),flush=True)
