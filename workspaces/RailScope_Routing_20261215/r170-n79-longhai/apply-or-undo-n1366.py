
import sqlite3,pathlib,json,hashlib,os,subprocess,sys
D=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215\r149-hongan-acceptance')
exec((D/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from contextlib import ExitStack
day='2026-12-18'
ids={'N1366':'GTFS:20261218:47000N136600'}
P=D.parent/'r170-n79-longhai'/'native-n1366'
O=D.parent/'r170-n79-longhai'/'formal-n1366'
def j(p):return json.loads(p.read_text('utf8'))
def js(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def put(c,table,values):c.execute('insert into '+table+' values ('+','.join('?'*len(values))+')',values)
def one(c,q,p=()):return c.execute(q,p).fetchone()
def save(p,x):
 with p.open('x',encoding='utf8') as w: w.write(js(x));w.flush();os.fsync(w.fileno())
def stats(c):return one(c,"select count(*),count(corridor) from run where day=? and record='dated_plan'",(day,))
def refresh(c):
 q=one(c,"select value from meta where key='report'")
 if not q:return
 a=json.loads(q[0])
 for d0 in a.get('operating_days',[]):
  if d0.get('day')==day:d0['bound']=stats(c)[1]
 if 'routing_final' in a:a['routing_final']={why or 'bound':n for why,n in c.execute('select reason,count(*) from run group by reason')}
 c.execute("update meta set value=? where key='report'",(js(a),))
def reverse(c,rows):
 for z in rows:
  R,C,old=z['run'],z['corridor'],z['old']
  assert one(c,'select count(*) from run where corridor=?',(C,))==(1,) and one(c,'select corridor from run where id=?',(R,))==(C,)
  assert one(c,'select source from corridor where id=?',(C,))==(z['note'],)
  assert one(c,'select count(*) from motion where run=?',(R,))==(z['motions'],)
  assert c.execute('delete from reference_route_recovery where run=? and as_of=? and strategy=?',(R,day,'r171-yanzhou-reversal-simulation')).rowcount==1
  c.execute('delete from motion where run=? and day=?',(R,day))
  assert c.execute('update run set corridor=?,reason=? where id=? and corridor=?',(old[11],old[12],R,C)).rowcount==1
  c.execute('delete from corridor where id=?',(C,))
  for l in z['leg_ids']:
   assert not one(c,'select 1 from motion where leg=? limit 1',(l,))
   assert one(c,'select profile from leg where id=?',(l,))[0].startswith('r171-yanzhou-sim-')
   c.execute('delete from leg where id=?',(l,))
  assert one(c,'select * from run where id=?',(R,))==tuple(old)
 refresh(c)
undofile=O/'rollback-preimage.json'
if sys.argv[-1]=='undo':
 with sqlite3.connect(BASE.as_uri()+'?mode=rw',uri=True,isolation_level=None,timeout=20) as c:
  c.execute('pragma foreign_keys=on');c.execute('begin immediate');reverse(c,j(undofile)['rows']);c.commit()
 print('rollback complete')
 raise SystemExit
stages=[]
fixed_graph='99f3f6a354c9bbff0139467cbf7a8126677db36ba25cf02d30ee2958139b5656'
v=j(P/'receipt.json');cases=j(P/'cases.json')
assert len(cases)==len(ids)==1 and v['isolated_only'] and v['native_runs']==1 and v['negative_points']==2
assert v['original_points']==sum(len(q['samples']) for q in cases)==38
assert graph_sig()==fixed_graph
with opened(P/'research.sqlite') as t, opened(BASE) as oldb:
 from frontier_exact import ARCHIVES,scan
 feed=scan(*ARCHIVES['plan:GTFS-PASSENGER:20261215:pre1228'],{r.split(':')[-1] for r in ids.values()})
 for code,R in ids.items():
  cs=next(q for q in cases if q['id']==R and q['day']==day)
  st=stops(t,R)
  k=R.split(':')[-1]
  assert ('20261218',feed[0][k]) in feed[1]
  assert sorted(feed[2][k])==[(v0[1]+1,v0[2],v0[4],v0[5]) for v0 in st]
  assert st==stops(oldb,R) and cs['stops']==len(st) and len(cs['negatives'])==2
  cid=one(t,'select corridor from run where id=? and day=?',(R,day))[0]
  note=one(t,'select source from corridor where id=?',(cid,))[0]
  assert '模拟参考' in note and cid=='r171-yanzhou-sim-'+code+'-'+day
  ev=j(P/'event.json')
  assert ev['kind']=='station_reversal' and ev['run']==R and ev['day']==day and ev['station']=='YZK'
  assert ev['arrival']==28620 and ev['departure']==30120 and ev['arrival_forward']!=ev['departure_forward']
  assert ev['graph']==fixed_graph and ev['contact_witnesses'][4]['positive'] and len(ev['contact_witnesses'])==len(st)
  holds=[sto[2] for sto,pf in zip(st,ev['contact_witnesses'],strict=True) if not pf['positive']]
  stages.append((code,R,P,dict(corridor=cid, graph=fixed_graph,note=note,
     stop_hash=hashlib.sha256(js(st).encode()).hexdigest(),unconfirmed_passenger_contacts=holds,
     waived_edges=[]),v,
     cs))
O.mkdir(exist_ok=False)
save(O/'formal-cases.json',[x[-1] for x in stages])
with sqlite3.connect(BASE.as_uri()+'?mode=rw',uri=True,isolation_level=None,timeout=20) as c,ExitStack() as stack:
 c.execute('pragma foreign_keys=on');c.execute('pragma synchronous=FULL')
 c.execute('begin immediate')
 pre=[];keep={};before=stats(c)
 try:
  for code,R,p,s,v,cs in stages:
   t=stack.enter_context(opened(p/'research.sqlite'))
   old=one(c,'select * from run where id=?',(R,))
   st=stops(c,R); rr=one(t,'select * from run where id=?',(R,))
   assert old and old[1:3]==(day,code) and old[11] is None and rr[:11]==old[:11] and rr[13:]==old[13:]
   assert st==stops(t,R) and hashlib.sha256(js(st).encode()).hexdigest()==s['stop_hash']
   keep[R]=st
   assert not one(c,'select 1 from motion where run=?',(R,)) and not one(c,'select 1 from reference_route_recovery where run=?',(R,))
   co=list(one(t,'select * from corridor where id=?',(s['corridor'],)))
   assert len(json.loads(co[3]))==len(st)-1 and not one(c,'select 1 from corridor where id=?',(co[0],))
   mp={}
   for n in json.loads(co[3]):
    z=one(t,'select * from leg where id=?',(n,))
    assert not one(c,'select 1 from leg where profile=? and origin=? and destination=?',z[1:4])
    mp[n]=c.execute('insert into leg(profile,origin,destination,edges,points) values(?,?,?,?,?)',z[1:]).lastrowid
   co[3]=js([mp[n] for n in json.loads(co[3])]);put(c,'corridor',co)
   ms=t.execute('select * from motion where day=? and run=?',(day,R)).fetchall()
   for a in ms:put(c,'motion',(*a[:5],mp[a[5]],a[6]))
   proof=dict(user_instruction='N1366直接彻底解决；用户确认兖州站内换向',model='simulation_reference',station_reversal=ev,verified_real_train_route=False,graph_unchanged=s['graph'],waived_edges_only_for_this_run=s['waived_edges'],route_endpoints_with_passenger_contact_unconfirmed=s['unconfirmed_passenger_contacts'],stop_hash=s['stop_hash'],native_isolated=v)
   put(c,'reference_route_recovery',(R,day,'r171-yanzhou-reversal-simulation',js(proof)))
   assert c.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null",(co[0],R,day)).rowcount==1
   pre.append(dict(run=R,code=code,corridor=co[0],old=old,leg_ids=list(mp.values()),motions=len(ms),note=s['note']))
  save(undofile,dict(before=before,rows=pre))
  refresh(c)
  assert stats(c)==(before[0],before[1]+1) and not c.execute('pragma foreign_key_check').fetchone()
  c.execute('savepoint rollback_rehearsal')
  reverse(c,pre)
  assert stats(c)==before
  assert all(stops(c,z['run'])==keep[z['run']] for z in pre)
  c.execute('rollback to rollback_rehearsal')
  c.execute('release rollback_rehearsal')
  assert stats(c)==(before[0],before[1]+1)
  c.commit()
 except BaseException:
  c.rollback();raise
 try:
  e=os.environ.copy();e.update(RS_PUBLISH_DB=str(BASE),RS_CASES=str(O/'formal-cases.json'),RS_RECEIPT=str(O/'formal-native.json'),RS_FORMAL_VERIFY='1')
  exe=D.parent/'r135-dated-terminal'/'native-clock'/'target'/'debug'/'railscope-fixture-replay.exe'
  subprocess.run([str(exe)],env=e,check=True,timeout=240)
  n=j(O/'formal-native.json')
  assert not n['isolated_only'] and n['native_runs']==1 and n['original_points']==38 and n['negative_points']==2
  for z in pre:
   assert one(c,'select corridor from run where id=?',(z['run'],))==(z['corridor'],)
   assert stops(c,z['run'])==keep[z['run']] and one(c,'select count(*) from motion where run=? and day=?',(z['run'],day))==(z['motions'],)
  assert graph_sig()==stages[0][3]['graph']
  save(O/'formal-readback.json',dict(day=day,before=before,after=stats(c),runs=[{k:z[k] for k in ('run','code','corridor','motions')} for z in pre],native=n,verified_dispatch=False,graph_unchanged=True))
 except BaseException:
  c.execute('begin immediate')
  try:reverse(c,pre);c.commit()
  except BaseException:c.rollback();raise
  raise
 print(js(j(O/'formal-readback.json')))
