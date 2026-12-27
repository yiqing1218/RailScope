"""Build a small read-only Harbin throat native replay fixture for D522/D521 both dates."""
import hashlib,itertools,json,math,runpy,sqlite3
from pathlib import Path
from shapely.ops import substring
P=Path(__file__).resolve().parent;g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import contact,sources,stops
D=json.loads((P/'R228-xintang-huizhou-16-splice.json').read_text('utf8'))
assert D['graph']==g['graph_sig']()

O=P/'r228-xintang-huizhou-native';O.mkdir(exist_ok=False)
def near(a,z):return 111195*math.hypot((a[0]-z[0])*math.cos(math.radians((a[1]+z[1])/2)),a[1]-z[1])
cases=[]
with g['opened'](g['BASE']) as b,g['opened'](g['CAN']) as c,sqlite3.connect(O/'research.sqlite') as t:
 GS,_=sources(c); C=g['Scoped'](c,b,set(g['rd'](P/'R222-xintang-guangshan-field-corridors-v4.json')['guarded_fields'])|set(g['rd'](P/'R222-xintang-guangshan-field-corridors-v4.json')['guarded_same_way_approach'])); maxleg=220000
 for ddl, in b.execute("select sql from sqlite_schema where type='table' and sql is not null and name not like 'sqlite_%'"):t.execute(ddl)
 t.execute('pragma foreign_keys=on')
 def put(tab,v,ignore=False):t.execute('insert '+('or ignore ' if ignore else '')+'into '+tab+' values ('+','.join('?'*len(v))+')',v)
 for z in b.execute("select * from meta where key<>'report'"):put('meta',z)
 for r in D['rows']:
  if r['code'] not in ('D7104',):continue
  sel=r['best'];assert sel['graph'] and not sel['bad_time']
  archive=r['run']
  fullparts=[[[*k] for k in json.loads(e) if abs(k[2]-k[3])>1e-8] for e, in b.execute("select l.edges from (select distinct start,end,leg from quarantine_crossing_motion_v1 where run=? and stationary=0 order by start,end,leg) m join leg l on l.id=m.leg",[archive])]
  j=next(n for n,q in enumerate(g['calls'](b,archive)) if q[1]=='XWQ');i=j-1
  for k,leg,p in sel['mods']:fullparts[k]=p
  assert not any(C.edge(q[0]) for p in fullparts for q in p)
  full=C.search.validate(fullparts);assert full
  for dated in [{'run':archive,'day':'2026-12-03','corridor':None}]+r['same_exact_day']:
   rid,day=dated['run'],dated['day'];ss=stops(b,rid)
   assert g['calls'](b,rid)==g['calls'](b,archive) and len(fullparts)==len(ss)-1 and not dated['corridor']
   src=b.execute('select * from run where id=?',[rid]).fetchone()
   for k in {x[2] for x in ss}:put('station',b.execute('select * from station where id=?',[k]).fetchone(),True)
   put('source',b.execute('select * from source where id=?',[src[10]]).fetchone(),True)
   G=[];parts=[]
   for A,(x,z) in zip(fullparts,itertools.pairwise(ss),strict=True):
    v=[];m=0.
    for e,d,f,h in A:
     for pp in substring(GS(e)[1],f,h,normalized=True).coords:
      dd=near(v[-1],pp) if v else 0
      if v and dd<1e-7:continue
      m+=dd;v.append([*pp,m])
    assert len(v)>1
    maxleg+=1;parts.append(maxleg);G.append(v)
    put('leg',(maxleg,'r222-'+str(maxleg),x[2],z[2],g['js'](A),g['js'](v)))
   assert all(near(a[-1],z[0])<.01 for a,z in itertools.pairwise(G))
   co='r228-xintang-huizhou-preview-'+hashlib.sha256(rid.encode()).hexdigest()[:16]
   put('corridor',(co,'mixed',g['js'](full),g['js'](parts),sum(p[-1][2] for p in G),'automatic_reference',
      'ISOLATED ONLY: Xintang Guangshan-field same-berth candidate; other platform/operation assignments not confirmed'))
   put('run',(*src[:11],co,'',*src[13:]))
   for st in ss:put('stop',st)
   def add(x,z,leg,still):
    for k in range(x//600,(z-1)//600+1):put('motion',(day,k,x,z,rid,leg,still))
   frames=[];missing=[]
   for k,(x,z) in enumerate(itertools.pairwise(ss)):
    q=G[k]
    orig=fullparts[k][0]; p=contact(c,GS,x[2],orig[0],orig[2])
    if not p['positive']:missing.append(x[2])
    if x[5]>x[4]:
     add(x[4],x[5],parts[k],1)
     if k==j:frames.append([(x[4]+x[5])//2,q[0][:2]])
    add(x[5],z[4],parts[k],0)
    for f in ((.1,.33,.67,.9) if k in (i,j) else (.25,.75)):
     s=x[5]+int((z[4]-x[5])*f)
     ll=q[-1][2]*(s-x[5])/(z[4]-x[5])
     for a,b0 in itertools.pairwise(q):
      if ll<=b0[2]:
       h=(ll-a[2])/(b0[2]-a[2]);frames.append([s,[a[l]+h*(b0[l]-a[l]) for l in (0,1)]]);break
   last=fullparts[-1][-1]
   if not contact(c,GS,ss[-1][2],last[0],last[3])['positive']:missing.append(ss[-1][2])
   assert missing==['HUA']
   cases.append(dict(run=rid,day=day,corridor=co,station_index=j,kind='xintang-guarded-both-dates',train=r['code'],
       stops=[list(q[2:6]) for q in ss],samples=frames,shared_splice_name=sel['signature'],other_platform_geometry_unverified=missing))
 assert len(cases)==2 and not t.execute('pragma foreign_key_check').fetchone()
 (O/'cases.json').write_text(g['js'](cases),'utf8')
 print([(x['train'],x['day'],len(x['samples']),x['other_platform_geometry_unverified']) for x in cases],flush=True)
