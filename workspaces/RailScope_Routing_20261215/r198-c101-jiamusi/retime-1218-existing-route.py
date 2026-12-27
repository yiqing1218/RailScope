"""Use the existing route with target-day clocks; never copy leg/geometry records."""
import collections,itertools,json,math,os,runpy,subprocess,sys
from contextlib import closing
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
for k in ('opened','BASE','CAN','graph_sig','h','Scoped','one','calls','motions','run','counts','js','connect','refresh','rd','save'):globals()[k]=g[k]
from frontier_exact import ARCHIVES,scan,travel
O=P/'formal-dated-1218-retimed'; D='2026-12-18'; SD='2026-12-03'
S=P/'dated-1218-retimed-plan.json'
def stage():
 report=[]
 b=opened(BASE);c=opened(CAN)
 approved=set()
 for eid,tags in c.execute("select e.id,o.tags from entity e join edge d on d.id=e.id join source_object o on o.ref=e.source_ref where e.class='yard' and e.status='operating'"):
  t=json.loads(tags)
  if t.get('railway')=='rail' and t.get('gauge') in (None,'1435') and t.get('railway:traffic_mode')!='freight' and t.get('usage')!='freight' and t.get('passenger')!='no' and t.get('access') not in ('no','private') and t.get('electrified')!='no':approved.add(eid)
 sc=Scoped(c,b,approved)
 raw=json.loads((P/'dated-reuse-1218-yard-holds.json').read_text('utf8'))
 allrows=[(r,run(b,r)) for r,k,x in raw if k=='different_dated_station_calls']
 ids={'GTFS:20261203:'+r.split(':',2)[-1] for r,v in allrows}
 okgtfs={}
 for s in {rr[6] for r,rr in allrows if rr is not None} | {run(b,r)[6] for r in ids}:
  okgtfs[s]=scan(*ARCHIVES[s],{r.split(':',2)[-1] for r,v in allrows})
 skip=collections.Counter()
 for t,q in allrows:
  k=t.split(':',2)[-1];r='GTFS:20261203:'+k;p=run(b,r)
  if not p or not q or not p[7] or q[7]:skip['already_bound_or_no_donor']+=1;continue
  old,tgt=calls(b,r),calls(b,t)
  if [x[:3] for x in old]!=[x[:3] for x in tgt] or len(tgt)<2:
   skip['different_stop_sequence']+=1;continue
  if old==tgt or (p[0],q[0])!=(SD,D) or p[1:4]!=q[1:4] or p[-1]!=q[-1] or (q[4]!=tgt[0][4] or q[5] not in tgt[-1][3:5]):
   skip['identity_or_clock_guard']+=1;continue
  x=one(b,'select verification,source from corridor where id=?',(p[7],))
  evidence=one(b,'select strategy,evidence from reference_route_recovery where run=?',(r,))
  txt=' '.join([x[1],evidence[0] if evidence else '']).lower()
  if x[0]!='automatic_reference' or any(w in txt for w in ('\u6a21\u62df','simulat','counterfactual','isolated')):
   skip['scoped_simulation']+=1;continue
  if any(one(b,sql,(a,z)) for a,z in [(t,r)] for sql in [
     'select 1 from train_operating_instance i join train_identity_event e on e.instance_id=i.instance_id where i.representative_run in (?,?) limit 1',
     'select 1 from train_motion_reuse where target_run in (?,?) limit 1']):
   skip['explicit_event_or_indirect_source']+=1;continue
  good=True
  for a,d,meta,clocks in ((r,SD,p,old),(t,D,q,tgt)):
   feed=okgtfs[meta[6]]
   if (d.replace('-',''),feed[0].get(k)) not in feed[1] or sorted(feed[2].get(k,[]))!=[(v[0]+1,v[1],v[3],v[4]) for v in clocks]:
    good=False;break
  if not good:skip['raw_dated_stop_times_not_exact']+=1;continue
  mm=b.execute("select distinct m.start,m.end,l.id,l.origin,l.destination,l.edges,l.points from motion m join leg l on l.id=m.leg where m.run=? and m.day=? and stationary=0 order by m.start,m.end,l.id",(r,SD)).fetchall()
  if len(mm)!=len(tgt)-1:skip['source_motion_leg_count']+=1;continue
  new=[];seq=[];QA=[];prior=None; bad=None
  def add(a,z,leg,kind):
   if z>a:
    new.extend((D,i,a,z,t,leg,kind) for i in range(a//600,(z-1)//600+1))
  for (a,z),(a0,z0),(old_start,old_end,lg,o,d,j,G) in zip(itertools.pairwise(tgt),itertools.pairwise(old),mm):
   if (o,d)!=(a[1],z[1]) or (old_start,old_end)!=(a0[4],z0[3]):
    bad='source_effective_motion_mismatch';break
   pth=[tuple(v) for v in json.loads(j) if abs(v[2]-v[3])>1e-8]; pts=json.loads(G)
   if not pth or any(sc.edge(e) for e,*_ in pth) or not sc.search.validate([pth]) or not pts or pts[-1][2]<=0:
    bad='directed_geometry';break
   if prior is not None and math.dist(prior,pts[0][:2])>1e-7:
    bad='geometry_does_not_stitch';break
   prior=pts[-1][:2]
   if any(v is None for v in (a[3],a[4],z[3],z[4])) or a[4]<a[3] or z[4]<z[3] or z[3]<=a[4] or z[3]-a[4]<travel(sc,pth,q[1]):
    bad='target_time_not_feasible';break
   seq.append(pth)
   add(a[3],a[4],lg,1);add(a[4],z[3],lg,0)
   sec=(a[4]+z[3])//2;dist=pts[-1][2]*(sec-a[4])/(z[3]-a[4])
   hi=next(i for i,v in enumerate(pts) if v[2]>=dist)
   lo=pts[max(0,hi-1)];end=pts[hi]; f0=(dist-lo[2])/max(end[2]-lo[2],1e-9)
   QA.append([sec,[lo[k]+(end[k]-lo[k])*f0 for k in (0,1)]])
  if bad or not sc.search.validate(seq):
   skip[bad or 'whole_directed_chain']+=1;continue
  f=tgt[-1];add(f[3],f[4],mm[-1][2],2)
  nums=[0,len(QA)//2,len(QA)-1];samples=[QA[i] for i in sorted(set(nums))]
  report.append(dict(target=t,source=r,corridor=p[7],before=q,donor=p,tgt=tgt,src=old,motions=new,donor_motion_hash=h(motions(b,r,SD)),samples=samples,
    route_parts=[v[2] for v in mm],stop_count=len(tgt)))
 S.write_text(js(dict(graph=graph_sig(),rows=report,skip=dict(skip)))+'\n',encoding='utf8')
 print(js(dict(ready=len(report),skips=dict(skip),new_time_windows=sum(len(v['motions']) for v in report),copied_geometry=0)),flush=True)
def target_motions(db,r):
 return db.execute('select day,bucket,start,end,run,leg,stationary from motion where run=? order by day,bucket,start,end,leg,stationary',(r,)).fetchall()
def reverse(c,rows):
 for x in rows:
  t=x['target'];q=run(c,t)
  assert q[0]==D and q[7]==x['corridor'] and q[8]=='' and h(target_motions(c,t))==x['published_motion_hash']
  assert c.execute('delete from reference_route_recovery where run=? and strategy=?',(t,'r202-date-specific-retiming-existing-geometry')).rowcount==1
  assert c.execute('delete from motion where run=? and day=?',(t,D)).rowcount==len(x['motions'])
  assert c.execute("update run set corridor=NULL,reason=? where id=? and day=? and corridor=?",(x['before'][8],t,D,x['corridor'])).rowcount==1
 refresh(c)
def revert(rows):
 with closing(connect()) as c:
  c.execute('begin immediate')
  try:reverse(c,rows);c.commit()
  except BaseException:c.rollback();raise
def publish():
 doc=rd(S);assert doc['graph']==graph_sig()
 O.mkdir(exist_ok=False)
 results=[]
 with closing(connect()) as c:
  c.execute('begin immediate')
  try:
   before=counts(c)
   for x in doc['rows']:
    t,r,co=x['target'],x['source'],x['corridor']
    if list(run(c,t))!=x['before'] or list(run(c,r))!=x['donor']:continue
    assert [list(z) for z in calls(c,t)]==x['tgt'] and [list(z) for z in calls(c,r)]==x['src']
    assert h(motions(c,r,SD))==x['donor_motion_hash']
    assert not one(c,'select 1 from motion where run=?',(t,))
    assert not one(c,'select 1 from train_motion_reuse where target_run=?',(t,))
    assert not one(c,'select 1 from reference_route_recovery where run=?',(t,))
    c.executemany('insert into motion values (?,?,?,?,?,?,?)',x['motions'])
    x['published_motion_hash']=h(target_motions(c,t))
    proof=dict(model='same_existing_route_retimed_to_raw_target_service_day',authority='planned_reference_not_dispatch',source_day=SD,source_run=r,map_manifest=doc['graph'],clock_hash=h(x['tgt']),legs=x['route_parts'])
    c.execute('insert into reference_route_recovery values (?,?,?,?)',(t,D,'r202-date-specific-retiming-existing-geometry',js(proof)))
    assert c.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null",(co,t,D)).rowcount==1
    results.append(x)
   assert results
   save(O/'rollback.json',results)
   refresh(c)
   expected=[[d,n,b+(len(results) if d==D else 0)] for d,n,b in before]
   assert counts(c)==expected and not c.execute('pragma foreign_key_check').fetchone()
   c.execute('savepoint rehearsal');reverse(c,results);assert counts(c)==before
   c.execute('rollback to rehearsal');c.execute('release rehearsal')
   c.commit()
  except BaseException:c.rollback();raise
 try:
  use=sorted(results,key=lambda v:h(v['target']))
  pick=use[:5]
  save(O/'native-cases.json',[dict(run=r['target'],day=D,corridor=r['corridor'],
      stops=[v[1:] for v in r['tgt']],samples=r['samples'][1:2] or r['samples']) for r in pick])
  subprocess.run(['powershell.exe','-NoProfile','-File',str(P/'verify-retimed-1218.ps1')],cwd=P,env=os.environ|{'RAILSCOPE_NEXT_RESEARCH':str(BASE)},check=True,timeout=480)
  receipt=rd(O/'native-verified.json')
  assert receipt['cases']==len(pick) and receipt['wrong_day_checks']==len(pick) and receipt['verified_frames']>=len(pick)
  with closing(opened(BASE)) as b:
   for x in results:
    assert run(b,x['target'])[7]==x['corridor'] and h(target_motions(b,x['target']))==x['published_motion_hash']
    assert [list(y) for y in calls(b,x['target'])]==x['tgt']
   out=dict(added=len(results),day=D,before=before,after=counts(b),native=receipt,new_geometries=0)
   save(O/'formal-readback.json',out)
   print(js({k:v for k,v in out.items() if k not in ('before','after')}),flush=True)
 except BaseException:
  revert(results);raise
if __name__=='__main__':
 mode=sys.argv[-1]
 if mode=='stage':stage()
 elif mode=='publish':publish()
 elif mode=='undo':revert(rd(O/'rollback.json'))
 else:raise SystemExit('stage, publish, undo')
