
import collections,csv,json,math,functools,runpy
from pathlib import Path
from shapely import from_wkb
g=runpy.run_path("apply-dated-reuse.py"); b=g["opened"](g["BASE"]); c=g["opened"](g["CAN"])
rows=list(csv.DictReader(open("dated-1218-manual-holds.csv",encoding="utf-8-sig")))
@functools.lru_cache(None)
def arms(n):
 out=[]
 for eid,a,z,geo,way in c.execute("""with picked as materialized (select * from edge indexed by edge_from where from_node=? union select * from edge indexed by edge_to where to_node=?) select d.id,d.from_node,d.to_node,g.wgs84_wkb,e.source_ref from picked d cross join entity e on e.id=d.id cross join geometry g on g.entity_id=d.id where e.kind='rail' and e.status='operating'""",(n,n)):
  q=from_wkb(geo); s=list(q.coords)
  if z==n:s.reverse()
  lon,lat=s[0][:2]
  for x,y,*_ in s[1:]:
   x=(x-lon)*math.cos(math.radians(lat));y-=lat;h=math.hypot(x,y)
   if h>2e-6:out.append((eid,a==n,way,x/h,y/h));break
 return out
good=collections.defaultdict(list); grades=collections.Counter()
for row in rows:
 if row['issue']!='crossing_not_proven_switch_or_straight':continue
 ev=json.loads(row['evidence']); n=ev['nodes'][0]
 nd=c.execute('select source_ref from node where id=?',(n,)).fetchone()
 if not nd:continue
 raw=c.execute('select tags from source_object where ref=?',(nd[0],)).fetchone()
 if not raw or json.loads(raw[0]).get('railway')!='railway_crossing':continue
 a=arms(n)
 if len(a)!=4:grades['not_four']+=1;continue
 vw=[i for i,v in enumerate(a) if v[2]==row['incoming_way'] and v[1]!=ev['directions'][0]]
 vz=[i for i,v in enumerate(a) if v[2]==row['outgoing_way'] and v[1]==ev['directions'][1]]
 if len(vw)!=1 or len(vz)!=1 or vw==vz:grades['not_unique']+=1;continue
 def angle(i,j):
  v,w=a[i],a[j];return math.degrees(math.acos(max(-1,min(1,-v[3]*w[3]-v[4]*w[4]))))
 i,j=vw[0],vz[0]
 others=[k for k in range(4) if k not in (i,j)]
 al,ar=sorted([(angle(i,k),angle(j,l)) for k,l in (others,others[::-1])],key=max)[0]
 dev=angle(i,j)
 p=[k for k in others if a[k][2]==a[i][2]]
 q=[k for k in others if a[k][2]==a[j][2]]
 if len(p)==len(q)==1 and p!=q and max(angle(i,p[0]),angle(j,q[0]))<=8 and dev>=max(angle(i,p[0]),angle(j,q[0]))+2 and not set(json.loads(raw[0])) & {'switch','railway:switch','railway:slip','slip'}:
  good[row['donor']].append((nd[0],a[i][0],ev['directions'][0],a[j][0],ev['directions'][1],round(dev,2)))
 else:grades['ambiguous_or_straight']+=1

import hashlib, os, sys
reason="reference_crossing_conflict"
one=g['one']; jdump=g['js']
with_deps='--with-exact-dependents' in sys.argv
receipt=Path("formal-1203-crossing-quarantine-dependent.json" if with_deps else "formal-1203-crossing-quarantine.json")
def deps(conn,r,co):
 if one(conn,'select 1 from train_motion_reuse where target_run=?',(r,)):return None
 rows=conn.execute("select target_run,target_day,source_run,source_day,proof_sha256 from train_motion_reuse where source_run=? order by target_run",(r,)).fetchall()
 for t,d,s,sd,digest in rows:
  k=g['run'](conn,t)
  if not k or (k[0],k[7],k[8])!=(d,co,'') or sd!='2026-12-03' or d==sd or one(conn,'select 1 from motion where run=? limit 1',(t,)) or one(conn,'select 1 from train_motion_reuse where source_run=? limit 1',(t,)):
   return None
  if g['calls'](conn,r)!=g['calls'](conn,t):return None
 return rows
def matching(conn,r,proof):
 data=conn.execute("select distinct m.start,m.end,l.edges from motion m join leg l on l.id=m.leg where m.run=? and m.day='2026-12-03' and m.stationary=0 order by m.start,m.end",(r,)).fetchall()
 old=[p for a,z,E in data for p in json.loads(E) if abs(p[2]-p[3])>1e-8]
 return any((x[0],x[1],y[0],y[1]) in proof for x,y in zip(old,old[1:]))
def sha(x):
 return hashlib.sha256(jdump(x).encode()).hexdigest()
plan=[]
skips=collections.Counter()
for r,proof in sorted(good.items()):
 z=g['run'](b,r)
 if not z or z[0]!='2026-12-03' or not z[7]:skips['already_unbound_or_missing']+=1;continue
 d0=deps(b,r,z[7]) if with_deps else ()
 if d0 is None or (not with_deps and one(b,"select 1 from train_motion_reuse where source_run=? or target_run=? limit 1",(r,r))):
  skips['date_reuse_dependency']+=1;continue
 label=one(b,"select verification,source from corridor where id=?",(z[7],))
 if not label or label[0]!='automatic_reference' or any(q in label[1].lower() for q in ('simulat','counterfactual','isolated')):
  skips['scope']+=1;continue
 if not matching(b,r,{tuple(x[1:5]) for x in proof}):skips['current_motion_does_not_match']+=1;continue
 plan.append(dict(run=r,code=z[1],corridor=z[7],old_reason=z[8],proof=proof,dependencies=d0,motion_sha=sha(g['motions'](b,r,z[0])),stop_sha=sha(g['calls'](b,r))))
count0=one(b,"select count(*),count(corridor) from run where record='dated_plan' and day='2026-12-03'")
count18=one(b,"select count(*),count(corridor) from run where record='dated_plan' and day='2026-12-18'")
base_counts=g['counts'](b)
print('BEFORE',count0,count18,'IMPACT',collections.Counter(d[1] for p in plan for d in p['dependencies']),'MATCHED',len(good),'ELIGIBLE',len(plan),'SKIPS',dict(skips),flush=True)
b.close(); c.close()

def db_change(conn,action,rows):
 conn.execute("""create table if not exists quarantine_crossing_reference_v1(
    run text primary key references run(id), old_corridor text not null references corridor(id),
    old_reason text not null, evidence text not null, motion_sha text not null, stop_sha text not null)""")
 conn.execute("""create table if not exists quarantine_crossing_motion_v1(
    day text not null,bucket integer not null,start integer not null,end integer not null,
    run text not null references quarantine_crossing_reference_v1(run),leg integer not null references leg(id),stationary integer not null)""")
 conn.execute("create index if not exists quarantine_crossing_motion_v1_run on quarantine_crossing_motion_v1(run)")
 conn.execute("""create table if not exists quarantine_crossing_reuse_v1(
    target_run text primary key references run(id), target_day text not null, source_run text not null references run(id),
    source_day text not null, proof_sha256 text not null)""")
 for p in rows:
  r=p['run'];co=p['corridor'];old=p['old_reason']; day='2026-12-03'
  assert sha(g['calls'](conn,r))==p['stop_sha']
  d0=[tuple(x) for x in p.get('dependencies',())]
  assert deps(conn,r,co)==(d0 if action!='undo' else []),r
  saved=lambda:sha(conn.execute("select bucket,start,end,leg,stationary from quarantine_crossing_motion_v1 where run=? and day=? order by bucket,start,end,leg,stationary",(r,day)).fetchall())
  if action=='undo':
   assert one(conn,"select old_corridor,old_reason,motion_sha,stop_sha from quarantine_crossing_reference_v1 where run=?",(r,))==(co,old,p['motion_sha'],p['stop_sha'])
   assert saved()==p['motion_sha']
   assert not one(conn,"select 1 from motion where run=? limit 1",(r,))
   assert conn.execute("update run set corridor=?,reason=? where id=? and day=? and corridor is null and reason=?",(co,old,r,day,reason)).rowcount==1
   conn.execute("insert into motion select day,bucket,start,end,run,leg,stationary from quarantine_crossing_motion_v1 where run=?",(r,))
   assert sha(g['motions'](conn,r,day))==p['motion_sha']
   conn.execute("delete from quarantine_crossing_motion_v1 where run=?",(r,))
   conn.execute("delete from quarantine_crossing_reference_v1 where run=?",(r,))
   for d in d0:
    t,td,s,sd,digest=d
    assert one(conn,"select * from quarantine_crossing_reuse_v1 where target_run=?",(t,))==d
    assert conn.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null and reason=?",(co,t,td,reason)).rowcount==1
    conn.execute("insert into train_motion_reuse values(?,?,?,?,?)",d)
    conn.execute("delete from quarantine_crossing_reuse_v1 where target_run=?",(t,))
  else:
   assert sha(g['motions'](conn,r,day))==p['motion_sha']
   assert matching(conn,r,{tuple(x[1:5]) for x in p['proof']})
   assert not one(conn,"select 1 from motion where run=? and day<>? limit 1",(r,day))
   conn.execute("insert into quarantine_crossing_reference_v1 values(?,?,?,?,?,?)",(r,co,old,jdump(p['proof']),p['motion_sha'],p['stop_sha']))
   conn.execute("insert into quarantine_crossing_motion_v1 select day,bucket,start,end,run,leg,stationary from motion where run=? and day=?",(r,day))
   assert saved()==p['motion_sha']
   assert conn.execute("update run set corridor=NULL,reason=? where id=? and day=? and corridor=? and reason=?",(reason,r,day,co,old)).rowcount==1
   for d in d0:
    t,td,s,sd,digest=d
    conn.execute("insert into quarantine_crossing_reuse_v1 values(?,?,?,?,?)",d)
    assert conn.execute("delete from train_motion_reuse where target_run=? and source_run=? and proof_sha256=?",(t,r,digest)).rowcount==1
    assert conn.execute("update run set corridor=NULL,reason=? where id=? and day=? and corridor=? and reason=''",(reason,t,td,co)).rowcount==1
   n=conn.execute("delete from motion where run=? and day=?",(r,day)).rowcount
   assert n>0
   assert not one(conn,"select 1 from motion where run=? limit 1",(r,))
 g['refresh'](conn)

mode=sys.argv[1] if len(sys.argv)>1 else 'check'
assert mode in ('check','trial','apply','undo')
if mode!='check':
 db=g['connect']()
 if mode=='undo': plan=json.loads(receipt.read_text(encoding='utf8'))['runs']
 assert plan
 db.execute('begin immediate')
 try:
  db_change(db,mode,plan)
  cond="select count(*),count(corridor) from run where record='dated_plan' and day=?"
  expected=count0[1]+len(plan)*(1 if mode=='undo' else -1)
  assert one(db,cond,('2026-12-03',))==(count0[0],expected)
  impact=collections.Counter(d[1] for p in plan for d in p.get('dependencies',()))
  impact['2026-12-03']+=len(plan)
  sign=1 if mode=='undo' else -1
  expected_days=[[d,n,k+sign*impact[d]] for d,n,k in base_counts]
  assert g['counts'](db)==expected_days
  if mode=='trial':
   db.rollback()
   assert g['counts'](db)==base_counts
   print('TRIAL_ROLLED_BACK',len(plan),flush=True)
  else:
   if mode=='apply':
    g['save'](receipt,dict(graph=g['graph_sig'](),runs=plan,before=count0,after=[count0[0],expected],other_day=count18))
   db.commit()
   assert g['counts'](db)==expected_days
   print('COMMITTED',mode,len(plan),expected,'DATES',dict(impact),flush=True)
 except BaseException:
  db.rollback()
  raise
