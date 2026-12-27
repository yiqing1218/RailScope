"""Publish only isolated verified Guangzhou references, with exact date/geometry reuse."""
import collections,hashlib,itertools,json,os,runpy,sqlite3,subprocess,sys
from pathlib import Path
from contextlib import closing
P=Path(__file__).resolve().parent;W=P.parent
A=runpy.run_path(str(P/'apply-dated-reuse.py'))
BASE,CAN,opened,one,js,save,refresh,connect,counts,graph_sig,Scoped=(A[k] for k in ('BASE','CAN','opened','one','js','save','refresh','connect','counts','graph_sig','Scoped'))
from frontier_exact import ARCHIVES,scan,travel
NATIVE=W/'r135-dated-terminal'/'native-clock'/'target/debug/railscope-fixture-replay.exe'
BATCH='r207-guangzhou-east-diamond-verified-plan-reference'
R=P/'r207-formal-guangzhou-east-69'
FILES=((W/'r208-futian-through-native-v2',{'G6545','G6547','G6551','G6557','G6559','G6563','G6565','G6548'}),)
SCOPE={'2026-12-03','2026-12-18'}
def J(p):return json.loads(p.read_text('utf8'))
def H(x):return hashlib.sha256(js(x).encode('utf8')).hexdigest()
def put(c,t,q):c.execute('insert into '+t+' values('+','.join('?'*len(q))+')',q)
def scope(c):return [x for x in counts(c) if x[0] in SCOPE]
def stops(c,id):return c.execute('select * from stop where run=? order by seq',(id,)).fetchall()
def motion(c,id):return c.execute('select * from motion where run=? order by day,bucket,start,end,leg,stationary',(id,)).fetchall()
def resources():
 graph=graph_sig()
 source=P/'R207-guangzhou-east-full-terminal-v2.json'
 loc=P/'r207-guangzhou-east-native'
 fixed=[source,loc/'receipt.json',loc/'calendar-cases.json',loc/'validation-rows.json',loc/'remaining-ui-rows.json',loc/'research.sqlite']
 proofs={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in fixed}
 root='osm:node:13748926176'
 group={x['run']:x for f in ('formal-1203-crossing-quarantine.json','formal-1203-crossing-quarantine-dependent.json')
             for x in J(P/f)['runs'] if any(y[0]==root for y in x['proof'])}
 eligible={r.rsplit(':',1)[-1]:x['code'] for r,x in group.items() if all(y[0]==root for y in x['proof'])}
 doc=J(source); assert doc['graph']==graph=='99f3f6a354c9bbff0139467cbf7a8126677db36ba25cf02d30ee2958139b5656'
 assert len(group)==69 and len(eligible)==40 and len(doc['rows'])==80
 full={x['id']:x for x in doc['rows'] if x['status']=='complete'}
 held={x['id']:x for x in doc['rows'] if x['status']!='complete'}
 assert len(full)==66 and len(held)==14
 receipt=J(loc/'receipt.json');cs=J(loc/'calendar-cases.json')
 gates={v['id']:v for v in J(loc/'remaining-ui-rows.json')}
 verdict={v['id']:v for v in J(loc/'validation-rows.json')}
 assert set(full)=={x['id'] for x in cs}==set(verdict)==set(gates) and len(cs)==66
 assert receipt['isolated_only'] and receipt['native_runs']==66 and receipt['negative_points']==132 and receipt['original_points']==sum(len(x['samples']) for x in cs)==2166
 rows=[];excluded=[]; arch=collections.defaultdict(set)
 import functools
 from shapely.geometry import Point
 from frontier_exact import sources
 from all_faces import contact
 with closing(opened(BASE)) as b,closing(opened(CAN)) as m,closing(opened(loc/'research.sqlite')) as t:
  live_before=scope(b);c=Scoped(m,b,());gs,_=sources(m)
  for case in cs:
   rid=case['id']; r=one(t,'select * from run where id=?',(rid,)); arch[r[10]].add(rid.rsplit(':',1)[-1])
  arx={v:scan(*ARCHIVES[v],keys) for v,keys in arch.items()}
  @functools.lru_cache(None)
  def edge_ok(e,d):
   assert not c.edge(e)
   q=c.graph.edges[e]
   src=gs(e)[0];tp=one(m,'select tags from source_object where ref=?',(src,))
   if not tp:return False
   z=json.loads(tp[0])
   return q[4 if d else 5] and z.get('railway')=='rail' and z.get('railway:traffic_mode')!='freight' and z.get('usage')!='freight' and z.get('passenger')!='no' and z.get('service') not in ('yard','spur') and z.get('access') not in ('no','private')
  @functools.lru_cache(None)
  def contact_ok(st,e,f,proof):
   q=contact(m,gs,st,e,f)
   if q['positive']:return True
   w=int(q['way'].rsplit(':',1)[-1]);raw=json.loads(one(m,'select node_ids from source_way where osm_id=?',(w,))[0])
   label=one(b,'select name from station where id=?',(st,))[0]
   for v in proof:
    if not v.startswith('osm:node:'):continue
    n=int(v.rsplit(':',1)[-1]);z=one(m,'select longitude,latitude,tags from source_node where osm_id=?',(n,))
    if n in raw and z and Point(*z[:2]).distance(Point(*q['xy']))<1e-8:
     p=json.loads(z[2]);name=p.get('name:zh') or p.get('name') or ''
     if p.get('railway')=='stop' and p.get('train')=='yes' and p.get('subway')!='yes' and name.rstrip('\u7ad9')==label.rstrip('\u7ad9'):return True
   return False
  for case in cs:
   rid,d=case['id'],case['day'];key=rid.rsplit(':',1)[-1]
   old=one(b,'select * from run where id=?',(rid,));r=one(t,'select * from run where id=?',(rid,));ss=stops(b,rid)
   try:
    assert old and old[2]==eligible[key] and old[2]==full[rid]['code'] and old[1]==d and d in SCOPE and old[11] is None and old[:11]==r[:11] and old[13:]==r[13:] and ss==stops(t,rid),'source or fixture mismatch/already bound'
    assert not gates[rid]['unresolved'] and verdict[rid]['held']==0,'isolated held gate'
    assert not any(one(b,f'select 1 from {table} where {col}=? limit 1',(rid,)) for table,col in [('motion','run'),('train_motion_reuse','target_run'),('station_anchor_route_quarantine','run')]),'preexisting motion, reuse, or station quarantine'
    assert not one(b,'select 1 from train_operating_instance i join train_identity_event e using(instance_id) where i.representative_run=?',(rid,)),'identity event'
    assert not one(b,'select 1 from train_operating_instance i join train_number_section n using(instance_id) where i.representative_run=? group by i.instance_id having count(*)<>1 or min(n.code)<>?',(rid,old[2])),'identity section'
    prior=one(b,'select * from reference_route_recovery where run=?',(rid,))
    assert not prior or (prior[:3]==(rid,d,'shared_directional_corridor_with_station_contacts') and old[12]=='reference_crossing_conflict'),'prior recovery not eligible'
    a=arx[old[10]];assert (d.replace('-',''),a[0][key]) in a[1] and sorted(a[2][key])==[(v[1]+1,v[2],v[4],v[5]) for v in ss],'independent exact date/stop/clock mismatch'
    co=one(t,'select * from corridor where id=?',(r[11],));ln=[one(t,'select * from leg where id=?',(i,)) for i in json.loads(co[3])]
    paths=[[tuple(x) for x in json.loads(l[4])] for l in ln]
    assert paths==[[tuple(q) for q in p] for p in full[rid]['paths']],'strict proof route mismatch'
    assert all(edge_ok(e,di) for p in paths for e,di,*_ in p),'ineligible tagged edge or directional allowance'
    combined=c.search.validate(paths)
    assert combined==[tuple(x) for x in json.loads(co[2])] and len({q[0] for q in combined})==len(combined),'whole discontinuity, false crossing, or repeat'
    assert len(ln)==len(ss)-1 and all((l[2],l[3])==(v[2],w[2]) and 0<travel(c,p,old[2])<=w[4]-v[5] for l,p,(v,w) in zip(ln,paths,itertools.pairwise(ss),strict=True)),'ordered motion or clock mismatch'
    for j,z in enumerate(ss):
     pp={(paths[j-1][-1][0],paths[j-1][-1][3])} if j else set()
     if j<len(paths):pp.add((paths[j][0][0],paths[j][0][2]))
     assert all(contact_ok(z[2],e,f,tuple(full[rid]['contacts'][j])) for e,f in pp),('exact national passenger stop contact missing',z[2])
    ms=motion(t,rid);assert ms and all(q[5] in {l[0] for l in ln} for q in ms),'fixture motion'
    rows.append(dict(old=old,ss=ss,co=co,legs=ln,ms=ms,case=case,verdict=dict(variants=full[rid]['total']),receipt=receipt,fixture=loc.name,prior=prior,
         contacts=full[rid]['contacts']))
   except (AssertionError,KeyError) as problem:
    excluded.append([rid,repr(problem)])
 assert len(rows)+len(excluded)==66 and len({r['old'][0] for r in rows})==len(rows)
 return graph,sorted(rows,key=lambda q:(q['old'][1],q['old'][0])),live_before,proofs,excluded
def undo(c,u):
 for q in reversed(u['runs']):
  rid,day=q['old'][:2]
  assert tuple(q['new'])==one(c,'select * from run where id=?',(rid,)) and H(stops(c,rid))==q['stops']
  assert motion(c,rid)==[tuple(x) for x in q['motion']]
  assert c.execute('delete from reference_route_recovery where run=? and as_of=? and strategy=? and evidence=?',(rid,day,BATCH,q['evidence'])).rowcount==1
  if q['prior']:put(c,'reference_route_recovery',q['prior'])
  if q['reuse']:
   assert one(c,'select * from train_motion_reuse where target_run=?',(rid,))==tuple(q['reuse'])
   assert c.execute('delete from train_motion_reuse where target_run=? and proof_sha256=?',(rid,q['reuse'][-1])).rowcount==1
  else: assert c.execute('delete from motion where run=? and day=?',(rid,day)).rowcount==len(q['motion'])
  assert c.execute("update run set corridor=?,reason=? where id=? and day=? and corridor=? and reason=''",(q['old'][11],q['old'][12],rid,day,q['new'][11])).rowcount==1
 for r in u['created_corridors']:
  assert not one(c,'select 1 from run where corridor=? limit 1',(r[0],))
  assert one(c,'select * from corridor where id=?',(r[0],))==tuple(r)
  assert c.execute('delete from corridor where id=?',(r[0],)).rowcount==1
 for r in u['created_legs']:
  assert not one(c,'select 1 from motion where leg=? limit 1',(r[0],))
  assert not one(c,'select 1 from corridor,json_each(corridor.parts) where json_each.value=? limit 1',(r[0],))
  assert one(c,'select * from leg where id=?',(r[0],))==tuple(r)
  assert c.execute('delete from leg where id=?',(r[0],)).rowcount==1
 refresh(c)
def rollback(u):
 with closing(connect()) as c:
  c.execute('begin immediate')
  try:undo(c,u);c.commit()
  except BaseException:c.rollback();raise
if sys.argv[-1]=='undo':rollback(J(R/'rollback.json'));raise SystemExit
assert sys.argv[-1] in ('preflight','publish') and NATIVE.is_file()
graph,plans,baseline,hashes,excluded=resources()
summary={'held':excluded,'before':baseline,'hashes':hashes,'runs':[r['old'][0] for r in plans],'alignments':len({r['co'][2] for r in plans})}
print(js(summary),flush=True)
if sys.argv[-1]=='preflight':
 save(P/'R207-guangzhou-east-formal-preflight.json',summary);raise SystemExit
assert summary==J(P/'R207-guangzhou-east-formal-preflight.json') and plans
R.mkdir(exist_ok=False)
with closing(connect()) as c:
 c.execute('begin immediate')
 try:
  before=scope(c);assert before==baseline
  u=dict(before=before,created_corridors=[],created_legs=[],runs=[])
  corridors={};legs={};donors={};native={}
  # Templates and default legs go in once per signed alignment.
  for q in plans:
   co=q['co'];k=co[2];cid='r207-gzq-shared-'+H(json.loads(k))[:24]
   ids=[]
   for l in q['legs']:
    lk=l[2:]; pr='r207:leg:'+H(lk)[:24]
    if lk not in legs:
     old=one(c,'select * from leg where profile=? and origin=? and destination=?',(pr,*lk[:2]))
     if old:
      assert old[2:]==lk
      i=old[0]
     else:
      i=c.execute('insert into leg(profile,origin,destination,edges,points) values (?,?,?,?,?)',(pr,*lk)).lastrowid
      u['created_legs'].append((i,pr,*lk))
     legs[lk]=i
    ids.append(legs[lk])
   q['mapped']=ids;q['cid']=cid
   if k not in corridors or len(ids)>len(corridors[k][0]):
    corridors[k]=(ids,co,cid)
  for k,(ids,co,cid) in corridors.items():
   old=one(c,'select * from corridor where id=?',(cid,))
   value=(cid,'mixed',k,js(ids),co[4],'automatic_reference','RailScope/OSM \u00b7 已验全程拓扑的计划参考；不代表唯一或当天实际股道')
   if old:
    assert old[:3]==value[:3] and old[5:]==value[5:],(old[0],value[0])
   else:put(c,'corridor',value);u['created_corridors'].append(value)
  for q in plans:
   old=q['old'];rid,d,code=old[:3];ss=q['ss'];cid=q['cid'];ids=q['mapped']
   assert one(c,'select * from run where id=?',(rid,))==old and stops(c,rid)==ss
   for table,col in [('motion','run'),('train_motion_reuse','target_run'),('station_anchor_route_quarantine','run')]:
    assert not one(c,f'select 1 from {table} where {col}=? limit 1',(rid,)),(rid,table)
   assert not one(c,'select 1 from train_operating_instance i join train_identity_event e using(instance_id) where i.representative_run=?',(rid,))
   lm={l[0]:n for l,n in zip(q['legs'],ids)}
   ms=[(*r[:5],lm[r[5]],r[6]) for r in q['ms']]
   ph=H([code,rid.rsplit(':',1)[-1],cid,ids,[s[1:7] for s in ss],[(x[1],x[2],x[3],x[5],x[6]) for x in ms]])
   donor=donors.get(ph);reuse=None
   if donor:
    assert donor[1]!=d and not one(c,'select 1 from train_motion_reuse where target_run=?',(donor[0],))
    reuse=(rid,d,*donor,ph)
    put(c,'train_motion_reuse',reuse);ms=[]
   else:
    for z in ms:put(c,'motion',z)
    donors[ph]=(rid,d)
   prior=one(c,'select * from reference_route_recovery where run=?',(rid,))
   assert prior==q['prior']
   if prior:
    assert prior[0]==rid and prior[1]==d and prior[2]=='shared_directional_corridor_with_station_contacts' and old[12]=='reference_crossing_conflict',(rid,old[12],prior[:3])
    assert c.execute('delete from reference_route_recovery where run=? and as_of=? and strategy=? and evidence=?',prior).rowcount==1
   sh=H(ss)
   ev=js(dict(prior_reference_recovery=prior,model='verified_plan_reference',actual_dispatch_track_verified=False,unique_route_proven=False,
     same_physical_corridor=cid,dated_legs=ids,date_reuse_source=donor,graph_sha=graph,native_isolated=q['receipt'],stop_sha=sh,
     isolated_fixture=q['fixture'],exact_passenger_contacts=q['contacts'],evidence_sha256=hashes,cohort='Guangzhou east throat sole crossing root 13748926176',candidate_count=q['verdict']['variants'],verification='automatic_reference'))
   put(c,'reference_route_recovery',(rid,d,BATCH,ev))
   assert c.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null and reason=?",(cid,rid,d,old[12])).rowcount==1
   u['runs'].append(dict(old=old,new=one(c,'select * from run where id=?',(rid,)),motion=ms,stops=sh,prior=prior,evidence=ev,reuse=reuse))
   case=dict(q['case'],corridor=cid)
   case['samples']=[case['samples'][len(case['samples'])//2]]
   native.setdefault((cid,d,tuple(z[2] for z in ss)),case)
  save(R/'rollback.json',u);refresh(c);after=scope(c)
  assert after==[[d,n,k+sum(r['old'][1]==d for r in plans)] for d,n,k in before]
  assert not c.execute('pragma foreign_key_check').fetchone()
  c.execute('savepoint rehearsal');undo(c,u);assert scope(c)==before
  c.execute('rollback to rehearsal');c.execute('release rehearsal');assert scope(c)==after
  c.commit()
 except BaseException:c.rollback();raise
try:
 p=R/'formal-cases.json';save(p,list(native.values()))
 env=os.environ|dict(RS_PUBLISH_DB=str(BASE),RS_CASES=str(p),RS_RECEIPT=str(R/'native.json'),RS_FORMAL_VERIFY='1')
 subprocess.run([str(NATIVE)],env=env,cwd=str(R),timeout=1200,check=True)
 native_result=J(R/'native.json')
 assert not native_result['isolated_only'] and native_result['native_runs']==native_result['original_points']==len(native)
 assert native_result['negative_points']==len(native)*2
 with closing(opened(BASE)) as b:
  assert scope(b)==after and graph_sig()==graph
  for x in u['runs']:
   rid=x['old'][0]
   assert one(b,'select * from run where id=?',(rid,))==x['new'] and H(stops(b,rid))==x['stops'] and motion(b,rid)==x['motion']
   assert one(b,'select * from train_motion_reuse where target_run=?',(rid,))==x['reuse']
 result=dict(before=before,after=after,native=native_result,dated_reads=len(plans),source_run_reuses=sum(bool(x['reuse']) for x in u['runs']),
   evidence_sha256=hashes,held=excluded,codes=sorted({r['old'][2] for r in plans}),physical_corridors=len(corridors),corridors_created=len(u['created_corridors']),new_leg_count=len(u['created_legs']),actual_dispatch_not_proven=True)
 save(R/'readback.json',result);print(js(result),flush=True)
except BaseException:
 rollback(u)
 raise
