"""Build a tiny G301 preview on the verified graph; certification is deliberately local."""
import json,math,sqlite3,itertools,runpy
from pathlib import Path
from contextlib import closing
from shapely.ops import substring
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
for n in ('opened','BASE','CAN','graph_sig','one','calls','run','js','Scoped'):globals()[n]=g[n]
from frontier_exact import sources,contact,travel,stops
R='GTFS:20261218:240000G30140'; OLD='GTFS:20261203:240000G30140';D='2026-12-18'
doc=json.loads((P/'R209-g301-first-leg-search.json').read_text('utf8'))
assert doc['graph']==graph_sig()
first=next(v['first'] for v in doc['cases'] if v['origin_source_leg']==46225 and v['strict_whole'])
other=next(x for x in json.loads((P/'R202-diamond-bypass-secondary.json').read_text('utf8'))['results'] if x.get('example')=='G301')
second=next(y['whole_leg'] for y in other['candidates'] if y['whole_leg'])
with opened(BASE) as b0:
 hold=b0.execute('select parts from corridor where id=?',('205bfdcce0ca955e1d26bbe92c2506c0',)).fetchone()[0]
 parts=json.loads(hold)
 L=[first,second]+[json.loads(b0.execute('select edges from leg where id=?',(p,)).fetchone()[0]) for p in parts[2:]]
 L=[tuple(tuple(v) for v in p if abs(v[2]-v[3])>1e-8) for p in L]
proofs=json.loads((P/'R211-g301-local-platform-repair.json').read_text('utf8'))
exp=P/'R212-g301-expanded-platform-repair.json'
if exp.exists():proofs.update(json.loads(exp.read_text('utf8')))

xy=json.loads((P/'R216-g301-xinyang-window-proof.json').read_text('utf8'))
proofs.update(xy)
allow={a[0] for a in xy['4']['yard_used']}
assert len(allow)==6
for key,v in proofs.items():
 i=int(key); new=[tuple(map(tuple,q)) for q in v['new']]
 if i:L[i-1:i+1]=new
 else:L[0]=new[0]
hy=json.loads((P/'R210-g301-platform-and-line-witness.json').read_text('utf8'))['station_evidence'][7]['same_route_platform_candidates'][0]['contact']
E,F=hy['edge'],hy['f']; part=L[6]
j=next(i for i,(e,d,u,v) in enumerate(part) if e==E and min(u,v)+1e-8<F<max(u,v)-1e-8)
e,d,u,v=part[j]
L[6]=part[:j]+((e,d,u,F),)
L[7]=((e,d,F,v),)+part[j+1:]+L[7]
O=P/'r218-g301-preview-verified'; O.mkdir(exist_ok=False)
def near(a,z):
 return 111195*math.hypot((a[0]-z[0])*math.cos(math.radians((a[1]+z[1])/2)),a[1]-z[1])
with closing(opened(BASE)) as b,closing(opened(CAN)) as g0,sqlite3.connect(O/'research.sqlite') as t:
 gs,_=sources(g0)
 src=one(b,'select * from run where id=?',(R,)); ss=stops(b,R)
 assert src[11] is None
 assert calls(b,R)==calls(b,OLD)
 old=[(*st, *b.execute('select * from leg where id=?',(lid,)).fetchone()) for st,lid in zip([(a[5],z[4]) for a,z in itertools.pairwise(ss)],parts)]
 old_edges=[tuple(tuple(v) for v in json.loads(a[6]) if abs(v[2]-v[3])>1e-8) for a in old]
 qt=Scoped(g0,b,allow)
 assert len(L)==len(old)==len(ss)-1 and not any(qt.edge(e) for p in L for e,*_ in p)
 full=qt.search.validate(L);assert full and qt.created==allow
 changed=[i for i,a in enumerate(zip(L,old_edges)) if a[0]!=a[1]]
 loc=[(x[0][0],x[0][2]) for x in L]+[(L[-1][-1][0],L[-1][-1][3])]
 contacts=[bool(contact(g0,gs,s[2],e,f)['positive']) for s,(e,f) in zip(ss,loc)]
 print('contacts',contacts,flush=True);assert all(contacts)
 for ddl, in b.execute("select sql from sqlite_schema where type='table' and sql is not null and name not like 'sqlite_%'"):
  t.execute(ddl)
 t.execute('pragma foreign_keys=on')
 def put(tab,v):t.execute('insert into '+tab+' values ('+','.join('?'*len(v))+')',v)
 for z in b.execute("select * from meta where key<>'report'"):put('meta',z)
 for k in {s[2] for s in ss}:put('station',one(b,'select * from station where id=?',(k,)))
 put('source',one(b,'select * from source where id=?',(src[10],)))
 ids=[];Gs=[]
 for i,(p,old_leg,(a,z)) in enumerate(zip(L,old,itertools.pairwise(ss))):
  assert (a[2],z[2])==old_leg[4:6] and (a[5],z[4])==old_leg[:2] and 0<travel(qt,p,'G301')<=z[4]-a[5]
  G=[];acc=0
  for e,di,u,v in p:
   for xy in substring(gs(e)[1],u,v,normalized=True).coords:
    d=near(G[-1],xy) if G else 0.
    if G and d<1e-5:continue
    acc+=d;G.append([*xy,acc])
  m=0.
  for ii,x0 in enumerate(G):
   if ii:m+=near(G[ii-1],x0)
   x0[2]=m
  leg_id=max(x[2] for x in old)+10+i
  put('leg',(leg_id,'r218-g301-preview',a[2],z[2],js(p),js(G)))
  ids.append(leg_id);Gs.append(G)
 gaps=[round(near(a[-1],z[0]),5) for a,z in itertools.pairwise(Gs)]
 print('original point joins (m)',gaps,flush=True)
 assert all(near(a[-1],z[0])<.01 for a,z in itertools.pairwise(Gs))
 co='r218-g301-preview-only'
 put('corridor',(co,'mixed',js(full),js(ids),sum(p[-1][2] for p in Gs),'automatic_reference','ISOLATED SIMULATION REFERENCE: physical track candidates only; actual track assignment not verified'))
 for key in (OLD,R):
  rs=one(b,'select * from run where id=?',(key,))
  put('run',(*rs[:11],co,'',*rs[13:]))
  for z in stops(b,key):put('stop',z)
 def add(a,z,leg,kind):
  if z>a:
   for key,day in ((OLD,'2026-12-03'),(R,D)):
    for j in range(a//600,(z-1)//600+1):put('motion',(day,j,a,z,key,leg,kind))
 frames=[]
 for i,(a,z) in enumerate(itertools.pairwise(ss)):
  add(a[4],a[5],ids[i],1);add(a[5],z[4],ids[i],0)
  group=Gs[i]
  if a[5]>a[4]+1: frames.append([(a[4]+a[5])//2,group[0][:2]])
  for q in ((.08,.25,.5,.75,.92) if i in changed else (.5,)):
   s=a[5]+int((z[4]-a[5])*q)
   m=group[-1][2]*(s-a[5])/(z[4]-a[5])
   for u,v in itertools.pairwise(group):
    if m<=v[2]:
     h=(m-u[2])/(v[2]-u[2]);frames.append([s,[u[k]+h*(v[k]-u[k]) for k in (0,1)]]);break
 assert not t.execute('pragma foreign_key_check').fetchone()
 (O/'cases.json').write_text(js([dict(run=key,day=day,corridor=co,stops=[list(s[2:6]) for s in ss],samples=frames,changed_legs=changed,contacts=contacts) for key,day in ((OLD,'2026-12-03'),(R,D))]),encoding='utf8')
 rows=[dict(day=d,run=r,corridor=co,stops=len(ss),route_legs=len(L),geometric_join_m=gaps,platform_candidates=contacts) for r,d in ((OLD,'2026-12-03'),(R,D))]
 (O/'calendar-cases.json').write_text((O/'cases.json').read_text('utf8'),'utf8')
 (O/'validation-rows.json').write_text(js(rows),'utf8')
 (O/'remaining-ui-rows.json').write_text(js([dict(stop_index=i,station_code=z[2],reason='platform_candidate_not_confirmed') for i,z in enumerate(ss) if not contacts[i]]),'utf8')
 dec=dict(graph=graph_sig(),changed_legs=changed,frames=len(frames),map_platform_witnesses=contacts,simulation_only=True,formal_untouched=True,local_targeted_yard_roles=proofs['4']['yard_used'])
 (O/'receipt.json').write_text(js(dec),'utf8')
 print(js(dec),flush=True)
