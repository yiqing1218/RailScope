"""Apply conservative direct motion reuse without copying the production DB."""
import collections,functools,json,math,os,runpy,sqlite3,subprocess,sys
from contextlib import closing
from pathlib import Path
P=Path(__file__).resolve().parent
M=runpy.run_path(str(P/'scan-dated-reuse.py'))
opened,BASE,CAN,graph_sig,h,partition,eligible_label,Scoped=(M[x] for x in ('opened','BASE','CAN','graph_sig','h','partition','eligible_label','Scoped'))
BATCH=os.getenv('RS_REUSE_BATCH','exact')
assert BATCH in ('exact','1218-effective','1218-yard-inherit','1218-crossing-straight')
O=P/('formal-dated-exact-reuse' if BATCH=='exact' else 'formal-dated-1218-crossing' if BATCH=='1218-crossing-straight' else 'formal-dated-1218-yard' if BATCH=='1218-yard-inherit' else 'formal-dated-1218-effective'); R=O/'rollback.json'; CAND=P/'dated-reuse-candidates.json'; STAGE=P/('dated-reuse-validated.json' if BATCH=='exact' else 'dated-reuse-1218-crossing-validated.json' if BATCH=='1218-crossing-straight' else 'dated-reuse-1218-yard-validated.json' if BATCH=='1218-yard-inherit' else 'dated-reuse-1218-effective-validated.json')
def one(c,s,a=()):return c.execute(s,a).fetchone()
def rd(p):return json.loads(p.read_text('utf8'))
def js(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def save(p,x):
 with p.open('x',encoding='utf8') as f:f.write(js(x));f.flush();os.fsync(f.fileno())
def calls(c,r):return c.execute('select seq,station,code,arrival,departure from stop where run=? order by seq',(r,)).fetchall()
def run(c,r):return one(c,'select day,code,origin,destination,departure,arrival,source,corridor,reason,stop_count from run where id=? and record=?',(r,'dated_plan'))
def motions(c,r,d):return c.execute('select bucket,start,end,leg,stationary from motion where run=? and day=? order by bucket,start,end,leg,stationary',(r,d)).fetchall()
def counts(c):
 return [list(v) for v in c.execute("select day,count(*),count(corridor) from run where record='dated_plan' group by day order by day")]
def refresh(c):
 v=one(c,"select value from meta where key='report'")
 if not v:return
 j=json.loads(v[0]);now={a:n for a,_,n in counts(c)}
 for a in j.get('operating_days',[]):
  if a.get('day') in now:a['bound']=now[a['day']]
 if 'routing_final' in j:j['routing_final']={why or 'bound':n for why,n in c.execute('select reason,count(*) from run group by reason')}
 c.execute("update meta set value=? where key='report'",(js(j),))
def connect():
 c=sqlite3.connect(BASE.as_uri()+'?mode=rw',uri=True,isolation_level=None,timeout=25)
 c.execute('pragma foreign_keys=on');c.execute('pragma synchronous=FULL');return c
def restore(c,rows):
 for t,d,s,a,co,reason,proof in rows:
  actual=one(c,'select * from train_motion_reuse where target_run=?',(t,))
  assert actual==(t,d,s,a,proof)
  assert c.execute("update run set corridor=NULL,reason=? where id=? and day=? and corridor=? and reason=''",(reason,t,d,co)).rowcount==1
  assert c.execute('delete from train_motion_reuse where target_run=? and proof_sha256=?',(t,proof)).rowcount==1
 refresh(c)
def undo(rows):
 with closing(connect()) as c:
  c.execute('begin immediate')
  try:restore(c,rows);c.commit()
  except BaseException:c.rollback();raise
def check_target(b,t,d,s,sd,co,reason,fp,period):
 a,z=run(b,s),run(b,t)
 if not a or not z or a[0]!=sd or z[0]!=d or a[1:6]!=z[1:6] or a[-1]!=z[-1] or a[7]!=co or z[7] is not None or z[8]!=reason:
  return False
 if not (period==partition(a[6],sd)==partition(z[6],d) and s.split(':',2)[-1]==t.split(':',2)[-1]):
  return False
 if one(b,'select 1 from train_motion_reuse where target_run in (?,?) limit 1',(t,s)) or one(b,'select 1 from motion where run=? limit 1',(t,)):
  return False
 if one(b,'select 1 from reference_route_recovery where run=?',(t,)):
  return False
 if one(b,'select 1 from train_operating_instance i join train_identity_event e on e.instance_id=i.instance_id where i.representative_run in (?,?) limit 1',(s,t)):
  return False
 return fp==h(calls(b,t))
def stage_data():
 by=rd(CAND); assert by['graph']==graph_sig()
 skip=collections.Counter();valid=[]
 with closing(opened(BASE)) as b,closing(opened(CAN)) as g:
  ctx=Scoped(g,b,())
  @functools.lru_cache(None)
  def leg(j):
   info=one(b,'select origin,destination,edges,points from leg where id=?',(j,))
   if not info:return None
   p=tuple(tuple(x) for x in json.loads(info[2]) if abs(x[2]-x[3])>1e-8)
   if not p or any(ctx.edge(e) for e,*_ in p) or not ctx.search.validate([p]):return None
   points=json.loads(info[3])
   if len(points)<2 or not all(len(z)==3 and all(math.isfinite(t) for t in z) for z in points):return None
   if points[-1][2]<=0:return None
   return info[:2],p,points[0][:2],points[-1][:2]
  @functools.lru_cache(None)
  def donor(s,sd,co,fp):
   raw=calls(b,s)
   if h(raw)!=fp:return 'source_clock_changed',None
   cor=one(b,'select verification,source,parts from corridor where id=?',(co,))
   if not cor or cor[0]!='automatic_reference' or not eligible_label(cor[1]):return 'not_verified_label',None
   ms=motions(b,s,sd)
   parts=json.loads(cor[2])
   records={}
   for bk,a,z,j,k in ms:
    if z<=a or k not in (0,1):return 'invalid_motion',None
    records.setdefault((a,z,j,k),set()).add(bk)
   if not records or any(sorted(bk)!=list(range(a//600,(z-1)//600+1)) for (a,z,j,k),bk in records.items()):return 'bucket_mismatch',None
   mm=sorted((a,z,j) for a,z,j,k in records if k==0)
   if len(mm)!=len(raw)-1 or [j for a,z,j in mm]!=parts:return 'motion_parts_disagree',None
   chain=[]
   for (s0,t0),(a,z,j) in zip(zip(raw,raw[1:]),mm):
    x=leg(j)
    if (a,z)!=(s0[4],t0[3]) or not x or x[0]!=(s0[1],t0[1]):return 'leg_topology_or_timetable',None
    # Dwell must use the same departing leg and exact timetable window.
    if s0[3]<s0[4] and (s0[3],s0[4],j,1) not in records:return 'dwell_missing',None
    chain.append(x)
   if not ctx.search.validate([x[1] for x in chain]):return 'whole_course_does_not_stitch',None
   if any(math.dist(x[3],y[2])>1e-7 for x,y in zip(chain,chain[1:])):return 'motion_geometry_does_not_stitch',None
   samples=[mm[i][0]+(mm[i][1]-mm[i][0])//2 for i in sorted({0,len(mm)//2,len(mm)-1})]
   return 'ok',[h(ms),samples,len(raw)]
  for d,t,sd,s,co,fp,reason,period in by['rows']:
   if not check_target(b,t,d,s,sd,co,reason,fp,period):
    skip['target_mismatch_or_live_reference']+=1;continue
   k,proof=donor(s,sd,co,fp)
   if k!='ok':skip[k]+=1;continue
   valid.append([d,t,sd,s,co,fp,reason,period,*proof])
  groups=collections.Counter(a[0] for a in valid)
  out=dict(graph=by['graph'],baseline=counts(b),valid=len(valid),counts=dict(sorted(groups.items())),skip=dict(skip),rows=valid)
  with STAGE.open('w',encoding='utf8') as f:f.write(js(out))
  print(js({k:v for k,v in out.items() if k not in ('rows','baseline')}),flush=True)
def publish(mode):
 q=rd(STAGE);assert q['graph']==graph_sig()
 rows0=q['rows']
 if mode=='pilot':
  a=collections.defaultdict(list)
  for z in rows0:a[z[0]].append(z)
  rows0=[v for d,ls in sorted(a.items()) for v in ls[:2 if d=='2026-12-18' else 1]]
 if not rows0:raise SystemExit('No validated compatible rows')
 O.mkdir(exist_ok=False)
 selected=[]; samples={}
 with closing(connect()) as c:
  c.execute('begin immediate')
  try:
   before=counts(c); dated=collections.Counter()
   @functools.lru_cache(None)
   def still(s,sd,fp,dig):return h(calls(c,s))==fp and h(motions(c,s,sd))==dig
   for d,t,sd,s,co,fp,reason,period,dig,ts,sc in rows0:
    if not check_target(c,t,d,s,sd,co,reason,fp,period) or not still(s,sd,fp,dig):continue
    proof=h(['RAILSCOPE_SAME_PERIOD_EXACT_TIMETABLE_V1',q['graph'],BATCH,period,s,sd,t,d,co,fp,dig])
    assert c.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null",(co,t,d)).rowcount==1
    c.execute('insert into train_motion_reuse values (?,?,?,?,?)',(t,d,s,sd,proof))
    selected.append([t,d,s,sd,co,reason,proof]);dated[d]+=1
    slot=d if BATCH=='exact' else d+':'+str(int(h(t)[:8],16)%(4 if BATCH=='1218-yard-inherit' else 12))
    if slot not in samples or h(t)<h(samples[slot]['target']):samples[slot]=dict(target=t,source=s,day=d,source_day=sd,corridor=co,seconds=ts[1:2] or ts,stop_count=sc)
   assert selected
   save(R,dict(graph=q['graph'],mode=mode,rows=selected))
   save(O/'native-cases.json',list(samples.values()))
   refresh(c)
   expected=[[d,n,b+dated[d]] for d,n,b in before]
   assert counts(c)==expected and not c.execute('pragma foreign_key_check').fetchone()
   c.execute('savepoint undo_rehearsal');restore(c,selected);assert counts(c)==before
   c.execute('rollback to undo_rehearsal');c.execute('release undo_rehearsal')
   c.commit()
  except BaseException:c.rollback();raise
 try:
  subprocess.run(['powershell.exe','-NoProfile','-File',str(P/'verify-dated-reuse.ps1')],cwd=P,env=os.environ|{'RAILSCOPE_NEXT_RESEARCH':str(BASE)},check=True,timeout=650)
  n=rd(O/'native-verified.json')
  assert n['cases']==len(samples) and n['positives']==sum(len(v['seconds']) for v in samples.values()) and n['wrong_day_checks']==len(samples)
  assert graph_sig()==q['graph']
  with closing(opened(BASE)) as c:
   for t,d,s,sd,co,reason,proof in selected:
    assert one(c,'select day,corridor,reason from run where id=?',(t,))==(d,co,'')
    assert one(c,'select * from train_motion_reuse where target_run=?',(t,))==(t,d,s,sd,proof)
    assert not one(c,'select 1 from motion where run=? limit 1',(t,))
   out=dict(mode=mode,added=len(selected),added_by_day=dict(dated),before=before,after=counts(c),native=n,motion_rows_copied=0)
   save(O/'formal-readback.json',out)
   print(js({k:v for k,v in out.items() if k not in ('before','after')}),flush=True)
 except BaseException:
  undo(selected);raise
if __name__=='__main__':
 k=sys.argv[-1]
 if k=='stage':stage_data()
 elif k in ('publish','pilot'):publish(k)
 elif k=='undo':undo(rd(R)['rows'])
 else:raise SystemExit('Choose stage, publish, pilot or undo')
