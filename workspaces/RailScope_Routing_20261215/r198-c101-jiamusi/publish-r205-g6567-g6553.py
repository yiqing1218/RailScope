
import sys,json,sqlite3,runpy,os,subprocess,hashlib
from pathlib import Path
from contextlib import closing,ExitStack
P=Path(__file__).resolve().parent
A=runpy.run_path(str(P/'apply-dated-reuse.py'))
BASE,opened,one,js,save,refresh,connect,counts,graph_sig=(A[k] for k in ('BASE','opened','one','js','save','refresh','connect','counts','graph_sig'))
from frontier_exact import ARCHIVES,scan
R=P/'r205-formal-g6567-g6553-v3'
days={'2026-12-03','2026-12-18'}
BATCH='r205-shared-g6567-g6553-planned-reference'
NATIVE=P.parent/'r135-dated-terminal'/'native-clock'/'target/debug/railscope-fixture-replay.exe'
assert NATIVE.is_file() and 'research.sqlite'==BASE.name
label='RailScope/OSM · 核验计划参考（可行走法，非唯一，不代表实际调度股道）'
def J(p):return json.loads(p.read_text('utf8'))
def H(a):return hashlib.sha256(js(a).encode()).hexdigest()
def M(db,r,table):
 if table=='stop':return db.execute('select * from stop where run=? order by seq',(r,)).fetchall()
 if table=='motion':return db.execute('select * from motion where run=? order by day,bucket,start,end,leg,stationary',(r,)).fetchall()
def rows(b):
 return [v for v in counts(b) if v[0] in days]
def put(c,t,v):c.execute('insert into '+t+' values('+','.join('?'*len(v))+')',v)
def undo(c,u):
 ids={l['new'][0] for l in u['runs']}
 assert {r[0] for r in c.execute('select id from run where corridor=?',(u['corridor'][0],))}==ids
 for q in u['runs']:
  rid,day=q['old'][:2]
  assert tuple(q['new'])==one(c,'select * from run where id=?',(rid,))
  assert [tuple(x) for x in q['motion']]==M(c,rid,'motion') and H(M(c,rid,'stop'))==q['stop_sha']
  assert c.execute('delete from reference_route_recovery where run=? and as_of=? and strategy=? and evidence=?',(rid,day,BATCH,q['evidence'])).rowcount==1
  if q['prior']:put(c,'reference_route_recovery',q['prior'])
  assert c.execute('delete from motion where run=? and day=?',(rid,day)).rowcount==len(q['motion'])
  assert c.execute('update run set corridor=?,reason=? where id=? and day=? and corridor=?',(q['old'][11],q['old'][12],rid,day,u['corridor'][0])).rowcount==1
 assert one(c,'select * from corridor where id=?',(u['corridor'][0],))==tuple(u['corridor'])
 assert c.execute('delete from corridor where id=?',(u['corridor'][0],)).rowcount==1
 for a in u['created_legs']:
  assert one(c,'select * from leg where id=?',(a[0],))==tuple(a)
  assert not one(c,'select 1 from motion where leg=? limit 1',(a[0],))
  assert not one(c,'select 1 from corridor co,json_each(co.parts) p where p.value=? limit 1',(a[0],))
  assert c.execute('delete from leg where id=?',(a[0],)).rowcount==1
 refresh(c)
def rollback(u):
 with closing(connect()) as c:
  c.execute('begin immediate')
  try:undo(c,u);c.commit()
  except BaseException:c.rollback();raise
if sys.argv[-1]=='undo':rollback(J(R/'rollback.json'));raise SystemExit
assert sys.argv[-1] in ('preflight','publish')
with ExitStack() as stack:
 groups={}
 for tag,code,key in [('g6567','G6567','65000G656702'),('g6553','G6553','65000G655307')]:
  p=P/('r205-'+tag+'-native');t=stack.enter_context(opened(p/'research.sqlite'));receipt=J(p/'receipt.json')
  cs=J(p/'calendar-cases.json');assert receipt['isolated_only'] and receipt['native_runs']==2 and receipt['negative_points']==4 and receipt['original_points']==sum(len(x['samples']) for x in cs)
  groups[code]=(t,cs,key,receipt)
 pack=[]; canon=None; graph=graph_sig();assert graph=='99f3f6a354c9bbff0139467cbf7a8126677db36ba25cf02d30ee2958139b5656'
 with opened(BASE) as b:
  for code,(t,cs,key,receipt) in groups.items():
   for k in cs:
    rid,day=k['id'],k['day'];assert day in days and rid=='GTFS:'+day.replace('-','')+':'+key
    r=one(t,'select * from run where id=?',(rid,));old=one(b,'select * from run where id=?',(rid,));ss=M(b,rid,'stop')
    assert old[11] is None and old[2]==code and old[:11]==r[:11] and old[13:]==r[13:] and ss==M(t,rid,'stop')
    arc=scan(*ARCHIVES[old[10]],{key});assert (day.replace('-',''),arc[0][key]) in arc[1] and sorted(arc[2][key])==[(v[1]+1,v[2],v[4],v[5]) for v in ss]
    co=one(t,'select * from corridor where id=?',(r[11],))
    if canon is None:canon=co[2]
    assert json.loads(co[2])==json.loads(canon)
    parts=[one(t,'select * from leg where id=?',(n,)) for n in json.loads(co[3])]
    assert [(l[2],l[3]) for l in parts]==[(a[2],z[2]) for a,z in zip(ss,ss[1:])]
    ms=M(t,rid,'motion'); assert ms
    pack.append((code,k,old,ss,co,parts,ms,receipt))
 assert len(pack)==4
 before=None
 cid='r205-shared-'+H(json.loads(canon))[:24]
 print(js({'preflight':'ok','corridor':cid,'runs':[q[1]['id'] for q in pack]}),flush=True)
 if sys.argv[-1]=='preflight':raise SystemExit
 R.mkdir(exist_ok=False)
 with closing(connect()) as c:
  c.execute('begin immediate')
  try:
   before=rows(c);u=dict(before=before,corridor=None,created_legs=[],runs=[])
   newpaths={}; caseplans={}
   for code,k,old,ss,co,parts,ms,receipt in pack:
    rid,day=k['id'],k['day']
    assert one(c,'select * from run where id=?',(rid,))==old and M(c,rid,'stop')==ss
    for table,col in [('motion','run'),('train_motion_reuse','target_run'),('station_anchor_route_quarantine','run')]:
     assert not one(c,f'select 1 from {table} where {col}=? limit 1',(rid,)),(rid,table)
    assert not one(c,'select 1 from train_operating_instance i join train_identity_event e using(instance_id) where i.representative_run=?',(rid,))
    remap={}
    for leg in parts:
     lk=(leg[2],leg[3],leg[4],leg[5]); h='r205:shared:'+H(lk)[:24]
     if lk not in newpaths:
      rec=one(c,'select * from leg where profile=? and origin=? and destination=?',(h,*lk[:2]))
      assert rec is None
      i=c.execute('insert into leg(profile,origin,destination,edges,points) values (?,?,?,?,?)',(h,*lk)).lastrowid
      u['created_legs'].append((i,h,*lk));newpaths[lk]=i
     remap[leg[0]]=newpaths[lk]
    caseplans[rid]=([remap[l[0]] for l in parts], [(*row[:5],remap[row[5]],row[6]) for row in ms])
   assert len(newpaths)==6
   q=next(x for x in pack if x[0]=='G6553')
   L=caseplans[q[1]['id']][0]
   co=(cid,'mixed',canon,js(L),q[4][4],'automatic_reference',label)
   assert not one(c,'select 1 from corridor where id=?',(cid,));put(c,'corridor',co);u['corridor']=co
   for code,k,old,ss,_,parts,ms,receipt in pack:
    rid,day=k['id'],k['day']; mp,mot=caseplans[rid]
    for a in mot:put(c,'motion',a)
    stop_sha=H(ss)
    prior=one(c,'select * from reference_route_recovery where run=?',(rid,))
    if prior:
     assert prior[:3]==(rid,day,'shared_directional_corridor_with_station_contacts') and old[12]=='reference_crossing_conflict'
     assert c.execute('delete from reference_route_recovery where run=? and as_of=? and strategy=? and evidence=?',prior).rowcount==1
    ev=js(dict(prior_reference_recovery=prior,model='verified_plan_reference',actual_dispatch_track_verified=False,unique_route_proven=False,geometry_scope='same shared directed alignment; independent timetable and motion',same_physical_corridor=cid,dated_legs=mp,graph_sha=graph,native_isolated=receipt,stop_sha=stop_sha,route_candidates=30 if code=='G6567' else 36,restoration_reason=old[12],exact_osm_stop_evidence={'IOQ':11832440176,**({'Dongguan South':11832475203} if code=='G6553' else {})},status='automatic_reference'))
    put(c,'reference_route_recovery',(rid,day,BATCH,ev))
    assert c.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null and reason=?",(cid,rid,day,old[12])).rowcount==1
    u['runs'].append(dict(old=old,new=one(c,'select * from run where id=?',(rid,)),motion=M(c,rid,'motion'),evidence=ev,stop_sha=stop_sha,prior=prior))
   save(R/'rollback.json',u)
   refresh(c);after=rows(c);assert after==[[d,n,k+2] for d,n,k in before]
   assert not c.execute('pragma foreign_key_check').fetchone()
   c.execute('savepoint rollback_test');undo(c,u);assert rows(c)==before
   c.execute('rollback to rollback_test');c.execute('release rollback_test');assert rows(c)==after
   c.commit()
  except BaseException:c.rollback();raise
try:
 assert graph_sig()==graph
 cs=[dict(k,corridor=cid) for code,k,*_ in pack]
 save(R/'calendar-cases-full-isolation.json',cs)
 cs=[dict(k,samples=[k['samples'][0], k['samples'][len(k['samples'])//2], k['samples'][-1]]) for k in cs]
 save(R/'calendar-cases.json',cs)
 env=os.environ|dict(RS_PUBLISH_DB=str(BASE),RS_CASES=str(R/'calendar-cases.json'),RS_RECEIPT=str(R/'native-receipt.json'),RS_FORMAL_VERIFY='1')
 subprocess.run([str(NATIVE)],env=env,cwd=str(R),timeout=150,check=True)
 result=J(R/'native-receipt.json')
 assert not result['isolated_only'] and result['native_runs']==4 and result['negative_points']==8 and result['original_points']==12
 with opened(BASE) as b:
  assert rows(b)==after
  assert one(b,'select * from corridor where id=?',(cid,))==co
  for a in u['runs']:
   rid=a['new'][0]
   assert one(b,'select * from run where id=?',(rid,))==a['new'] and M(b,rid,'motion')==a['motion'] and H(M(b,rid,'stop'))==a['stop_sha']
 save(R/'readback.json',dict(before=before,after=after,corridor=cid,runs=[r['new'][0] for r in u['runs']],native=result,shared_native_corridor_count=1,leg_count=6,map_unchanged=True,timetables_unchanged=True,actual_dispatch_not_proven=True))
 print(js(J(R/'readback.json')),flush=True)
except BaseException:
 rollback(u)
 raise
