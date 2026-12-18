import hashlib,json,os,sqlite3,subprocess,sys
from pathlib import Path
from contextlib import closing
P=Path(__file__).resolve().parent
exec((P.parent/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import ARCHIVES,scan
I=P/'isolated-c101'; O=P/'formal-c101'; U=O/'rollback-preimage.json'
def rd(p):return json.loads(p.read_text('utf8'))
def js(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def save(path,x):
 with path.open('x',encoding='utf8') as f:
  f.write(js(x));f.flush();os.fsync(f.fileno())
def one(c,sql,args=()):return c.execute(sql,args).fetchone()
def put(c,t,v):c.execute('insert into '+t+' values ('+','.join('?'*len(v))+')',v)
q=rd(I/'cases.json'); D,R,C=q['day'],q['run'],q['corridor']
assert (D,R,C)==('2026-12-18','GTFS:20261218:010000C10100','r198-c101-20261218-simulation')
STRATEGY='r198-c101-jiamusi-reversal-simulation'
GRAPH='99f3f6a354c9bbff0139467cbf7a8126677db36ba25cf02d30ee2958139b5656'
identity=[
 ('train_service_identity','service_id','c101-isolated-service'),
 ('train_operating_instance','instance_id','c101-isolated-run'),
 ('train_identity_observation','raw_run',R),
 ('train_identity_evidence','evidence_id','c101-jiamusi-user-confirmed'),
 ('train_number_section','instance_id','c101-isolated-run'),
 ('train_identity_event','instance_id','c101-isolated-run')]
def schema(c):
 # Key columns come from the shipped schema; a schema drift must abort the write.
 out=[]
 for tab,col,v in identity:
  cols=[r[1] for r in c.execute('pragma table_info('+tab+')')]
  assert cols[0]==col,(tab,cols)
  out.append((tab,col,v))
 return out
def stats(c):return one(c,"select count(*),count(corridor) from run where day=? and record='dated_plan'",(D,))
def report(c):
 v=one(c,"select value from meta where key='report'")
 if not v:return
 a=json.loads(v[0])
 for d in a.get('operating_days',[]):
  if d.get('day')==D:d['bound']=stats(c)[1]
 if 'routing_final' in a:a['routing_final']={why or 'bound':n for why,n in c.execute('select reason,count(*) from run group by reason')}
 c.execute("update meta set value=? where key='report'",(js(a),))
def undo(c,u):
 now=one(c,'select * from run where id=?',(R,))
 assert now==tuple(u['new']) and stops(c,R)==[tuple(x) for x in u['stops']]
 assert one(c,'select count(*) from run where corridor=?',(C,))==(1,)
 assert one(c,'select count(*) from motion where run=?',(R,))==(u['motions'],)
 for t,k,val,row in reversed(u['identity']):
  assert one(c,'select * from '+t+' where '+k+'=?',(val,))==tuple(row)
  assert c.execute('delete from '+t+' where '+k+'=?',(val,)).rowcount==1
 assert c.execute('delete from reference_route_recovery where run=? and as_of=? and strategy=?',(R,D,STRATEGY)).rowcount==1
 c.execute('delete from motion where run=? and day=?',(R,D))
 assert c.execute('update run set corridor=?,reason=? where id=? and day=? and corridor=?',(u['old'][11],u['old'][12],R,D,C)).rowcount==1
 assert one(c,'select * from corridor where id=?',(C,))==tuple(u['corridor'])
 c.execute('delete from corridor where id=?',(C,))
 for n in u['legs']:
  assert not one(c,'select 1 from motion where leg=? limit 1',(n,))
  assert not one(c,'select 1 from corridor cor,json_each(cor.parts) j where j.value=? limit 1',(n,))
  assert c.execute('delete from leg where id=? and profile like ?',(n,'r198-c101-sim-%')).rowcount==1
 assert one(c,'select * from run where id=?',(R,))==tuple(u['old'])
 report(c)
def conn():
 c=sqlite3.connect(BASE.as_uri()+'?mode=rw',uri=True,isolation_level=None,timeout=25)
 c.execute('pragma foreign_keys=on');c.execute('pragma synchronous=FULL')
 return c
def rollback(u):
 with closing(conn()) as c:
  c.execute('begin immediate')
  try:undo(c,u);c.commit()
  except BaseException:c.rollback();raise
if sys.argv[-1]=='undo':
 rollback(rd(U));print('Rolled back only the dated C101 publication');raise SystemExit
assert sys.argv[-1] in ('preflight','publish')
v=rd(I/'native-verified.json')
assert v['isolated_only'] and v['run']==R and v['points']==len(q['samples'])==48 and v['wrong_day']==2 and v['dwell_seconds']==1440
assert graph_sig()==GRAPH
k=R.rsplit(':',1)[1]
feed=scan(*ARCHIVES['plan:GTFS-PASSENGER:20261215:pre1228'],{k})
assert ('20261218',feed[0][k]) in feed[1]
with opened(I/'research.sqlite') as t,opened(BASE) as b:
 st=stops(t,R);assert st==stops(b,R)
 assert sorted(feed[2][k])==[(a[1]+1,a[2],a[4],a[5]) for a in st]
 assert [list(a[2:6]) for a in st]==q['stops']
 schema_rows=schema(t);assert schema_rows==schema(b)
 co=list(one(t,'select * from corridor where id=?',(C,)))
 assert '\u6a21\u62df\u53c2\u8003' in co[6] and co[5]=='automatic_reference'
 assert one(b,'select sql from sqlite_master where type=? and name=?',('view','train_operating_stop'))
 print(js({'preflight':'ok','database':str(BASE),'scope':D,'stats':stats(b),'identity':schema_rows}),flush=True)
 if sys.argv[-1]=='preflight':raise SystemExit
 b.rollback() # Release our own read snapshot before opening the writer.
 O.mkdir(exist_ok=False)
 with closing(conn()) as c:
  c.execute('begin immediate')
  try:
   before=stats(c)
   old=one(c,'select * from run where id=?',(R,)); ref=one(t,'select * from run where id=?',(R,))
   assert old and old[1:3]==(D,'C101') and old[11] is None and ref[:11]==old[:11] and ref[13:]==old[13:]
   assert stops(c,R)==st
   for table in ('motion','reference_route_recovery'):
    assert not one(c,'select 1 from '+table+' where run=? limit 1',(R,))
   assert not one(c,'select 1 from corridor where id=?',(C,))
   assert not one(c,'select 1 from train_operating_instance where representative_run=?',(R,))
   assert not one(c,'select 1 from train_identity_observation where '+schema_rows[2][1]+'=?',(R,))
   identities=[]
   for tab,col,val in schema_rows:
    assert not one(c,'select 1 from '+tab+' where '+col+'=?',(val,))
    a=one(t,'select * from '+tab+' where '+col+'=?',(val,));assert a
    put(c,tab,a);identities.append([tab,col,val,a])
   mp={}
   for n in json.loads(co[3]):
    a=one(t,'select * from leg where id=?',(n,))
    assert not one(c,'select 1 from leg where profile=? and origin=? and destination=?',a[1:4])
    mp[n]=c.execute('insert into leg(profile,origin,destination,edges,points) values(?,?,?,?,?)',a[1:]).lastrowid
   assert len(mp)==5
   co[3]=js(list(mp.values()));put(c,'corridor',co)
   ms=t.execute('select * from motion where day=? and run=?',(D,R)).fetchall()
   for a in ms:put(c,'motion',(*a[:5],mp[a[5]],a[6]))
   put(c,'reference_route_recovery',(R,D,STRATEGY,js(dict(model='simulation_reference',user_approval='Sentinel_628761c84988819185e090c85569fa6a',verified_real_train_route=False,passenger_contacts_verified=False,station='JMB',event='direction_change',seq=3,station_clock=q['ref_station_clock'],source_way=q['chosen_source_way'],native_isolated=v,graph_sha=GRAPH,waived_edges=[],stop_sha=hashlib.sha256(js(st).encode()).hexdigest()))))
   assert c.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null",(C,R,D)).rowcount==1
   new=one(c,'select * from run where id=?',(R,))
   u=dict(old=old,new=new,stops=st,identity=identities,corridor=co,motions=len(ms),legs=list(mp.values()),before=before)
   save(U,u);report(c)
   assert stats(c)==(before[0],before[1]+1)
   assert not c.execute('pragma foreign_key_check').fetchone()
   c.execute('savepoint rehearsal')
   undo(c,u);assert stats(c)==before
   c.execute('rollback to rehearsal');c.execute('release rehearsal')
   assert one(c,'select corridor from run where id=?',(R,))==(C,)
   c.commit()
  except BaseException:c.rollback();raise
try:
 assert graph_sig()==GRAPH
 env=os.environ|{'RAILSCOPE_NEXT_RESEARCH':str(BASE)}
 subprocess.run(['powershell.exe','-NoProfile','-File',str(P/'verify-c101-formal.ps1')],cwd=P,env=env,timeout=230,check=True)
 n=rd(O/'native-verified.json')
 assert not n['isolated_only'] and n['run']==R and n['points']==48 and n['wrong_day']==2 and n['explicit_reversal']
 with opened(BASE) as ck:
  assert one(ck,'select * from run where id=?',(R,))==new and stops(ck,R)==st
  assert one(ck,'select source from corridor where id=?',(C,))==(co[6],)
  result=dict(day=D,run=R,status='simulation_reference',before=before,after=stats(ck),verified_real_train_route=False,map_unchanged=True,timetable_unchanged=True,native=n)
  save(O/'formal-readback.json',result);print(js(result))
except BaseException:
 rollback(u);raise
