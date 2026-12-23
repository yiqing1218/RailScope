# Publish only a freshly re-verified, exact-dated planned route. Never overwrites a prior route.
from contextlib import closing
from pathlib import Path
import bisect, datetime, hashlib, json, math, os, re, sqlite3, subprocess, tempfile
from single_case_workbench import ROOT, DATA, CANONICAL, NATIVE, conn, valid_time_chain
from wide_pilot import Graph
from active_formal_map import resolve_map
DATABASE=DATA/'research'/'research.sqlite'
AUDIT=DATA/'operations'/'single-case-publication'
OVERLAY=resolve_map()['direction_overlay']
def j(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def h(x):return hashlib.sha256(x.encode()).hexdigest()
def save(path,obj):
 with path.open('x',encoding='utf8') as f:f.write(j(obj));f.flush();os.fsync(f.fileno())
def points(q, cc):
 out=[]; dist=0.
 for e,d,f,t in cc:
  z=q.shape(e); steps=[0.];met=q.edge(e)[4]
  for (x,y),(X,Y) in zip(z,z[1:]):
   steps.append(steps[-1]+math.hypot((x-X)*math.cos(math.radians((y+Y)/2)),y-Y))
  assert len(steps)>1 and steps[-1]>0
  step=[x/steps[-1] for x in steps]
  def pt(r):
   k=min(max(bisect.bisect_right(step,r)-1,0),len(step)-2)
   a,b=z[k:k+2];u=(r-step[k])/(step[k+1]-step[k]) if step[k+1]>step[k] else 0
   return (a[0]+(b[0]-a[0])*u,a[1]+(b[1]-a[1])*u)
  mids=[(r,P) for r,P in zip(step,z) if min(f,t)+1e-9<r<max(f,t)-1e-9]
  zz=[(f,pt(f))]+(mids if d else mids[::-1])+[(t,pt(t))]
  for w,xy in zz:
   m=dist+abs(w-f)*met
   if out and abs(out[-1][2]-m)<1e-6:
    assert math.dist(out[-1][:2],xy)<.000004
   else:out.append([*xy,m])
  dist+=met*abs(t-f)
 assert len(out)>=2 and abs(out[-1][2]-dist)<1e-6
 return out

def leg_identity(c,z,pts,o,d):
 val=j(z); base='single-case-signed-leg-v1:'+h(val)
 def get(p):return c.execute('select id,edges,points from leg where profile=? and origin=? and destination=?',(p,o,d)).fetchone()
 old=get(base)
 if old:
  assert json.loads(old[1])==z
  if json.loads(old[2])!=pts:
   base+=':geom:'+h(j(pts))
   old=get(base)
 if old:assert json.loads(old[1])==z and json.loads(old[2])==pts
 return base,old

def corridor_identity(c,station_seq,clips,pts):
 base='formal-single-case-v2:'+h(j([station_seq,clips]))[:40]
 profiles=[leg_identity(c,z,xy,a,b)[0] for a,b,z,xy in zip(station_seq,station_seq[1:],clips,pts)]
 # Only fork a version when a stored physical leg truly has different coordinates.
 return ('formal-single-case-v2:'+h(j([station_seq,clips,[h(j(x)) for x in pts]]))[:40] if any(':geom:' in x for x in profiles) else base)

def valid_proof(v, key, day, n):
 return (v.get("run"),v.get("day"))==(key,day) and n>0 and valid_time_chain(v) and len(v.get("legs",[]))==n and len(v.get("joins",[]))==n-1 and all(x.get("same_port_and_supported") is True for x in v["joins"])
def track_effectivity_errors(c,clips,days):
 # Same raw-source exact-date rules as grouped date reuse, applied before anchor publication.
 errors=[]
 first,last=min(days),max(days)
 for eid in sorted({z[0] for cc in clips for z in cc}):
  row=c.execute('select e.status,s.tags from entity e join source_object s on s.ref=e.source_ref where e.id=?',(eid,)).fetchone()
  if not row:errors.append([eid,'missing_source','']);continue
  state,raw=row
  if state!='operating':errors.append([eid,'status',state])
  tags=json.loads(raw)
  for k in ('start_date','opening_date','railway:opening_date','end_date','closed:date','disused:date','abandoned:date'):
   w=tags.get(k)
   if isinstance(w,str) and re.fullmatch(r'\d{4}-\d\d-\d\d',w) and ((k in ('start_date','opening_date','railway:opening_date') and w>first) or (k not in ('start_date','opening_date','railway:opening_date') and w<=last)):errors.append([eid,k,w])
 return errors

def terminal_dwell_interval(orig,st):
 # Some GTFS terminal calls retain a later published departure as the run end.
 # Accept exactly the two published endpoint clocks; never invent or correct either.
 arr,dep=st[-1][4:6]
 if orig[9]==arr:return None
 if isinstance(arr,int) and isinstance(dep,int) and arr<dep and orig[9]==dep:return (arr,dep)
 raise ValueError('terminal run header differs from published endpoint clocks')

def publish(proposal,spec,apply=True):
 if not __debug__:raise RuntimeError('Publication must not run with Python -O')
 active=resolve_map(verify=True)
 if CANONICAL!=active['canonical']:raise RuntimeError('Publication canonical differs from active formal map')
 key,day=proposal['run'],proposal['day']
 if (key,day)!=(spec['run'],spec['day']) or not re.fullmatch(r'[0-9A-Za-z:_-]{1,110}',key) or datetime.date.fromisoformat(day).isoformat()!=day:
  raise ValueError("exact proposal identity mismatch")
 clips=[x['clips'] for x in proposal['legs']]
 with closing(conn(CANONICAL)) as effectivity_graph:
  issues=track_effectivity_errors(effectivity_graph,clips,[day])
 if issues:return dict(status='track_effectivity_rejected',day=day,issues=issues)
 with tempfile.TemporaryDirectory(dir=ROOT) as td:
  fp=Path(td)/'proposal.json';fp.write_text(j(dict(day=day,run=key,legs=[dict(clips=x) for x in clips])),encoding='utf8')
  verifier=NATIVE.with_name("single_case_verify_mainline.exe")
  cmd=[str(verifier),str(CANONICAL),str(DATABASE),str(fp)]
  if spec.get('use_approved_direction_overlay') is True:cmd.append(str(OVERLAY))
  v=json.loads(subprocess.check_output(cmd,encoding='utf8',timeout=40,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
 if not valid_proof(v,key,day,len(clips)):return dict(status='official_recheck_failed',native=v)
 def fetch(c):
  return c.execute('select * from run where id=? and day=?',(key,day)).fetchone(),c.execute('select * from stop where run=? order by seq',(key,)).fetchall()
 def linked(c,n):
  return c.execute('select * from corridor where id=?',(n,)).fetchone()
 def frame(c):
  return c.execute('select * from motion where run=? order by bucket,start,end,stationary,leg',(key,)).fetchall()
 with closing(conn(DATABASE)) as c:
  orig,st=fetch(c)
  if not orig or orig[5]!='dated_plan':raise ValueError('missing exact dated plan')
  if orig[11]:
   other=linked(c,orig[11])
   if other and other[5]=='automatic_reference':
    old=[json.loads(c.execute('select edges from leg where id=?',(n,)).fetchone()[0]) for n in json.loads(other[3])]
    if old==clips:return dict(status='already_formal_verified',corridor=orig[11])
   return dict(status='existing_route_preserved',corridor=orig[11])
  assert len(st)==len(clips)+1 and not frame(c)
  assert not c.execute('select 1 from train_motion_reuse where target_run=?',(key,)).fetchone()
  assert not c.execute('select 1 from reference_route_recovery where run=?',(key,)).fetchone()
  terminal_hold=terminal_dwell_interval(orig,st)
  assert orig[8]==st[0][5] and all(x[4]<=x[5] for x in st[1:-1]) and all(x[5]<y[4] for x,y in zip(st,st[1:]))
  enc=j([x for cc in clips for x in cc]);station_seq=[x[2] for x in st]
  cid='formal-single-case-v2:'+h(j([station_seq,clips]))[:40]
 with closing(conn(CANONICAL)) as g:
  q=Graph(g);pts=[points(q,cc) for cc in clips]
 for xy,leg in zip(pts,v['legs']): assert abs(xy[-1][2]-leg['meters'])<.02
 with closing(conn(DATABASE)) as c:cid=corridor_identity(c,station_seq,clips,pts)
 if not apply:return dict(status='validated_no_write',corridor=cid)
 AUDIT.mkdir(parents=True,exist_ok=True)
 stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
 audit=AUDIT/(key.replace(':','_')+'-'+stamp)
 holds=[i for i,x in enumerate(v['joins'],1) if x['movement']=='scheduled_same_berth_reversal']
 ev=dict(reference_class='planned_reference',station_platform_status='pending_not_dispatch_confirmed',real_dispatch=False,original_stop_data_unchanged=True,witness_sha256=h(j(clips)),scheduled_reversals=holds,overlay=v.get('direction_overlay'),map_data_version=active['map_data_version'],map_sha256=active['sha256'],native_verifier_sha256=hashlib.sha256(verifier.read_bytes()).hexdigest(),native_notes=[{'leg':leg['index'],'notes':leg['notes']} for leg in v['legs'] if leg.get('notes')])
 if terminal_hold is not None:ev['published_terminal_dwell_s']=terminal_hold[1]-terminal_hold[0]
 corr=(cid,'verified-single-case-signed-plan',enc,None,sum(x[-1][2] for x in pts),'automatic_reference','正式径路计划参考；站台待核。不代表实际调度。')
 with closing(sqlite3.connect(DATABASE.resolve().as_uri()+'?mode=rw',uri=True,timeout=30)) as c:
  c.execute('pragma foreign_keys=on');c.execute('pragma synchronous=FULL');c.execute('begin immediate')
  try:
   assert fetch(c)==(orig,st) and not frame(c)
   assert corridor_identity(c,station_seq,clips,pts)==cid
   lids=[];newlegs=[]
   for i,z in enumerate(clips):
    val=j(z); o,d=station_seq[i:i+2]; prof,old=leg_identity(c,z,pts[i],o,d)
    if old:lid=old[0]
    else:
     lid=c.execute('insert into leg values(NULL,?,?,?,?,?)',(prof,o,d,val,j(pts[i]))).lastrowid
     newlegs.append(lid)
    lids.append(lid)
   corr=(*corr[:3],j(lids),*corr[4:])
   old=linked(c,cid)
   if old:assert old==corr
   else:c.execute('insert into corridor values(?,?,?,?,?,?,?)',corr)
   mo=[]
   def buckets(start,end,lid,hold):
    mo.extend((day,k,start,end,key,lid,hold) for k in range(start//600,(end-1)//600+1))
   for i,l in enumerate(lids):
    buckets(st[i][5],st[i+1][4],l,0)
    if i+1<len(lids) and st[i+1][5]>st[i+1][4]:buckets(st[i+1][4],st[i+1][5],l,2)
   if terminal_hold is not None:buckets(terminal_hold[0],terminal_hold[1],lids[-1],2)
   c.executemany('insert into motion values(?,?,?,?,?,?,?)',mo)
   assert c.execute("update run set corridor=?,reason='' where id=? and day=? and corridor is null",(cid,key,day)).rowcount==1
   c.execute('insert into reference_route_recovery values(?,?,?,?)',(key,datetime.datetime.now(datetime.timezone.utc).date().isoformat(),'signed_single_case_v2',j(ev)))
   save(audit.with_suffix('.rollback.json'),dict(old_run=orig,stops=st,corridor=cid,corridor_was_new=old is None,new_leg_ids=newlegs,motions=mo,v=v))
   assert fetch(c)==((*orig[:11],cid,'',orig[13]),st) and sorted(frame(c))==sorted(mo) and linked(c,cid)==corr
   c.commit()
  except BaseException:c.rollback();raise
 with closing(conn(DATABASE)) as c:
  assert fetch(c)==((*orig[:11],cid,'',orig[13]),st) and sorted(frame(c))==sorted(mo) and linked(c,cid)==corr
  ans=dict(status='formal_readback_pass',run=key,day=day,corridor=cid,motions=len(mo))
  save(audit.with_suffix('.readback.json'),ans)
  return ans
