"""Publish only the six accepted dated turnback simulations. Sparse reversible transaction."""
import collections,hashlib,itertools,json,os,sqlite3,subprocess,sys
from contextlib import closing
from pathlib import Path
P=Path(__file__).resolve().parent
exec((P.parent/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf8-sig'.replace('utf8','utf-8')).split('plans={}')[0])
from frontier_exact import ARCHIVES,scan,travel
from route_seam_events import seam_kind
I=P/'turnback-fixture';O=P/'formal-turnback-six';U=O/'rollback-preimage.json'
DAYS=('2026-12-03','2026-12-18')
TRIPS={'020000C11020':('C110','JMB'),'020000C94801':('C948','JMB'),'250000C26000':('C260','IEP')}
TARGETS={'GTFS:'+d.replace('-','')+':'+k for d,k in itertools.product(DAYS,TRIPS)}
GRAPH='99f3f6a354c9bbff0139467cbf7a8126677db36ba25cf02d30ee2958139b5656'
STRAT='r198-approved-six-station-turnback-simulation'
LABEL='\u6a21\u62df\u53c2\u8003\uff1a\u7ad9\u5185\u6298\u8fd4\uff1b\u5b9e\u9645\u8fd0\u8425\u8fdb\u8def\u548c\u4e58\u964d\u80a1\u9053\u672a\u786e\u8ba4'
def js(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def rd(p):return json.loads(p.read_text('utf8'))
def save(p,x):
 with p.open('x',encoding='utf8') as f:f.write(js(x));f.flush();os.fsync(f.fileno())
def one(c,s,a=()):return c.execute(s,a).fetchone()
def put(c,t,v):return c.execute('insert into '+t+' values ('+','.join('?'*len(v))+')',v)
def count(c):
 return [list(x) for x in c.execute("select day,count(*),count(corridor) from run where record='dated_plan' and day in (?,?) group by day order by day",DAYS)]
def refresh(c):
 z=one(c,"select value from meta where key='report'")
 if not z:return
 r=json.loads(z[0]); now={d:n for d,_,n in count(c)}
 for item in r.get('operating_days',[]):
  if item.get('day') in now:item['bound']=now[item['day']]
 if 'routing_final' in r:r['routing_final']={why or 'bound':n for why,n in c.execute('select reason,count(*) from run group by reason')}
 c.execute("update meta set value=? where key='report'",(js(r),))
def motion_rows(c,R,D):return [list(x) for x in c.execute('select * from motion where run=? and day=? order by 1,2,3,4,5,6,7',(R,D))]
def rollback_rows(c,U0):
 for row0 in U0['rows']:
  r,d,co=row0['run'],row0['day'],row0['corridor']; C=co[0]
  assert one(c,'select * from run where id=?',(r,))==tuple(row0['new'])
  assert one(c,'select * from corridor where id=?',(C,))==tuple(co)
  assert one(c,'select count(*) from run where corridor=?',(C,))==(1,)
  assert [list(z) for z in stops(c,r)]==row0['stops']
  assert motion_rows(c,r,d)==row0['motions']
  for tb,key,val,v in reversed(row0['identity']):
   assert one(c,'select * from '+tb+' where '+key+'=?',(val,))==tuple(v)
   assert c.execute('delete from '+tb+' where '+key+'=?',(val,)).rowcount==1
  assert c.execute('delete from reference_route_recovery where run=? and as_of=? and strategy=?',(r,d,STRAT)).rowcount==1
  c.execute('delete from motion where run=? and day=?',(r,d))
  assert c.execute('update run set corridor=?,reason=? where id=? and day=? and corridor=?',(row0['old'][11],row0['old'][12],r,d,C)).rowcount==1
  assert c.execute('delete from corridor where id=?',(C,)).rowcount==1
  for lg in row0['legs']:
   assert not one(c,'select 1 from motion where leg=? limit 1',(lg,))
   assert not one(c,'select 1 from corridor c,json_each(c.parts) j where j.value=? limit 1',(lg,))
   assert c.execute("delete from leg where id=? and profile like 'r198-sandbox-%'",(lg,)).rowcount==1
  assert one(c,'select * from run where id=?',(r,))==tuple(row0['old'])
 refresh(c)
def conn():
 c=sqlite3.connect(BASE.as_uri()+'?mode=rw',uri=True,isolation_level=None,timeout=25)
 c.execute('pragma foreign_keys=on');c.execute('pragma synchronous=FULL')
 return c
def undo(img):
 assert {r['run'] for r in img['rows']}==TARGETS and len(img['rows'])==6
 with closing(conn()) as c:
  c.execute('begin immediate')
  try:rollback_rows(c,img);c.commit()
  except BaseException:c.rollback();raise
if sys.argv[-1]=='undo':
 undo(rd(U));print('Reverted exactly six turnback simulations.');raise SystemExit
assert sys.argv[-1] in ('preflight','publish')
q=rd(I/'cases.json');receipt=rd(I/'native-verified.json')
assert len(q)==6 and {x['run'] for x in q}==TARGETS
assert len(receipt['results'])==6 and {x['run'] for x in receipt['results']}==TARGETS
assert receipt['isolated_only'] and receipt['points']==96 and receipt['wrong_day']==6
assert graph_sig()==GRAPH
stage=[]
with closing(opened(BASE)) as base,closing(opened(I/'research.sqlite')) as t,closing(opened(CAN)) as graph:
 ctx=Scoped(graph,base,());gs,_=sources(graph)
 archives={s:scan(*ARCHIVES[s],set(TRIPS)) for s in {one(base,'select source from run where id=?',(x,))[0] for x in TARGETS}}
 for case in q:
  r,d,C=case['run'],case['day'],case['corridor']
  old=one(base,'select * from run where id=?',(r,)); ref=one(t,'select * from run where id=?',(r,))
  k=r.rsplit(':',1)[1];code,station=TRIPS[k]
  assert old[1:3]==(d,code) and old[11] is None and ref[:11]==old[:11] and ref[13:]==old[13:]
  raw=stops(base,r); assert raw==stops(t,r) and [list(v[2:6]) for v in raw]==case['stops']
  feed=archives[old[10]]
  assert (d.replace('-',''),feed[0][k]) in feed[1] and sorted(feed[2][k])==[(v[1]+1,v[2],v[4],v[5]) for v in raw]
  assert len(raw)==3 and raw[1][2]==station and raw[1][5]>raw[1][4]
  assert C=='redemo:'+r and C==ref[11] and len(case['samples'])==16
  co=list(one(t,'select * from corridor where id=?',(C,)));assert co[5]=='automatic_reference'
  co[6]=LABEL
  legs=[one(t,'select * from leg where id=?',(n,)) for n in json.loads(co[3])]
  L=[tuple(map(tuple,json.loads(a[4]))) for a in legs]
  assert len(legs)==2 and [list(k) for k in L[0]+L[1]]==json.loads(co[2])
  assert not any(ctx.edge(e) for p in L for e,*_ in p)
  assert all(ctx.search.validate([p]) and 0<travel(ctx,p,code)<=z[4]-a[5] for (a,z),p in zip(itertools.pairwise(raw),L))
  assert seam_kind(*L,arrival=raw[1][4],departure=raw[1][5],connected=ctx.search.compatible)=='reversal_candidate'
  first=L[0][-1]; second=L[1][0]
  assert first[0]==second[0] and first[1]!=second[1] and abs(first[3]-second[2])<1e-8
  I0='instance:'+r; E0='evidence:'+r; S0='service:'+r
  ids=[('train_service_identity','service_id',S0),('train_operating_instance','instance_id',I0),
       ('train_identity_observation','raw_run',r),('train_identity_evidence','evidence_id',E0),
       ('train_number_section','instance_id',I0),('train_identity_event','instance_id',I0)]
  ids=[(table,key,value,list(one(t,'select * from '+table+' where '+key+'=?',(value,)))) for table,key,value in ids]
  assert ids[-1][-1]==[I0,1,'direction_change',E0]
  proof=dict(model='simulation_reference',approved_batch='Sentinel_a7e5eed5b7048191805b95dbceeeab73',real_operation_verified=False,actual_passenger_berth_verified=False,station=station,
     source_way=gs(first[0])[0],same_port=first[0],fraction=first[3],arrive_forward=first[1],departure_forward=second[1],
     clocks=raw[1][4:6],stop_sha=hashlib.sha256(js(raw).encode()).hexdigest(),graph_manifest_sha256=GRAPH)
  stage.append(dict(run=r,day=d,old=list(old),stops=[list(z) for z in raw],corridor=co,legs=legs,
          raw_motions=motion_rows(t,r,d),identity=ids,proof=proof))
 print(js(dict(preflight='ok',targets=len(stage),formal=count(base))),flush=True)
if sys.argv[-1]=='preflight':raise SystemExit
O.mkdir(exist_ok=True)
assert not any(O.iterdir())
img={'rows':[]}
with closing(conn()) as c:
 c.execute('begin immediate')
 try:
  img['before']=count(c)
  for a in stage:
   r,d,co=a['run'],a['day'],a['corridor']
   assert list(one(c,'select * from run where id=?',(r,)))==a['old'] and [list(s) for s in stops(c,r)]==a['stops']
   for tb in ('motion','reference_route_recovery'):
    assert not one(c,'select 1 from '+tb+' where run=? limit 1',(r,))
   prior=one(c,'select * from train_operating_instance where representative_run=?',(r,))
   if prior:
    assert prior[2:]==(d,r)
    assert one(c,'select instance_id,identity_status from train_identity_observation where raw_run=?',(r,))==(prior[0],'individual_source_record')
    assert c.execute('select code,from_seq,to_seq from train_number_section where instance_id=?',(prior[0],)).fetchall()==[(a['old'][2],0,2)]
    assert not one(c,'select 1 from train_identity_event where instance_id=?',(prior[0],))
    ev=a['identity'][-1][-1]
    a['identity']=[a['identity'][-3],('train_identity_event','instance_id',prior[0],[prior[0],*ev[1:]])]
   assert not one(c,'select 1 from corridor where id=?',(co[0],))
   for tb,k,val,v in a['identity']:
    assert not one(c,'select 1 from '+tb+' where '+k+'=?',(val,))
    put(c,tb,v)
   remap={}
   for l in a['legs']:
    assert not one(c,'select 1 from leg where profile=? and origin=? and destination=?',l[1:4])
    remap[l[0]]=c.execute('insert into leg(profile,origin,destination,edges,points) values(?,?,?,?,?)',l[1:]).lastrowid
   co[3]=js(list(remap.values()))
   put(c,'corridor',co)
   for m in a['raw_motions']:put(c,'motion',(*m[:5],remap[m[5]],m[6]))
   put(c,'reference_route_recovery',(r,d,STRAT,js(a['proof'])))
   assert c.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null",(co[0],r,d)).rowcount==1
   img['rows'].append(dict(run=r,day=d,new=list(one(c,'select * from run where id=?',(r,))),old=a['old'],stops=a['stops'],
        corridor=co,motions=motion_rows(c,r,d),identity=a['identity'],legs=list(remap.values())))
  save(U,img)
  refresh(c)
  expected=[[d,num,bound+3] for d,num,bound in img['before']]
  assert count(c)==expected and not c.execute('pragma foreign_key_check').fetchone()
  c.execute('savepoint rehearsal');rollback_rows(c,img);assert count(c)==img['before']
  c.execute('rollback to rehearsal');c.execute('release rehearsal');assert count(c)==expected
  c.commit()
 except BaseException:c.rollback();raise
try:
 subprocess.run(['powershell.exe','-NoProfile','-File',str(P/'verify-turnback-formal.ps1')],cwd=P,env=os.environ|{'RAILSCOPE_NEXT_RESEARCH':str(BASE)},timeout=230,check=True)
 n=rd(O/'native-verified.json')
 assert not n['isolated_only'] and n['points']==96 and n['wrong_day']==6 and {x['run'] for x in n['results']}==TARGETS
 assert graph_sig()==GRAPH
 with closing(opened(BASE)) as b:
  for row0 in img['rows']:
   r,d=row0['run'],row0['day']
   assert list(one(b,'select * from run where id=?',(r,)))==row0['new'] and [list(x) for x in stops(b,r)]==row0['stops']
   assert motion_rows(b,r,d)==row0['motions']
   assert one(b,'select source from corridor where id=?',(row0['corridor'][0],))==(LABEL,)
   proof=json.loads(one(b,'select evidence from reference_route_recovery where run=? and as_of=? and strategy=?',(r,d,STRAT))[0])
   assert not proof['real_operation_verified']
  out=dict(status='simulation_reference',before=img['before'],after=count(b),native=n,map_unchanged=True,timetables_unchanged=True)
  save(O/'formal-readback.json',out);print(js(out),flush=True)
except BaseException:
 undo(img);raise
