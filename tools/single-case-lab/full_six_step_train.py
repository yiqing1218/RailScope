"""Six-stage whole-train workflow. One entry point; no production writes."""
import argparse,collections,functools,hashlib,itertools,json,os,sqlite3,subprocess,time
from pathlib import Path
import sys
# Resolve timetable source before importing the modules that cache DB.
# The fixture remains available for historic deterministic regressions.
if '--current-timetable' in sys.argv:
 import single_case as _case_source
 _case_source.DB=_case_source.DATA/'research'/'research.sqlite'
from single_case_workbench import ROOT,NATIVE,CANONICAL,DB,DATA,conn
from wide_pilot import SQL
from similar_route_donor import collect as find_similar_routes, collect_indexed, choose_preflight_blocks, native_reuse_locks, whole_native_verified, same_run_proof_eligible
from station_joint_turn import supports_turn, verified_joint_candidates,local_through_candidates
from schedule_line_first import station_lines as booked_lines,station_centroid,classify,blocks,line_predicate,should_expand,signed_route_follows_line,change_call_candidates,operating_lines
from wide_joint_frontier import signed_contacts
from single_case_track_policy import SixStepGraph
from wide_joint_frontier import Reach
from station_multi_chain import candidate_chains
from joint_platform_repair import compact
from explicit_stop import station_ports as mapped_stop_ports
from fresh_station_candidates import boundary_candidates
from active_formal_map import resolve_map

def read(p):return json.loads(p.read_bytes())
def save(p,x):
 q=p.with_suffix('.new');q.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8');q.replace(p)
def sig(c):
 return (c[0],bool(c[1]),float(c[2]))
def end(c):
 return (c[0],bool(c[1]),float(c[3]))
def clean(c):
 return compact([x for x in c if abs(x[2]-x[3])>1e-8])
def chain_cuts(path,ends_at):
 return end(path[-1]) if ends_at else sig(path[0])
def donor_line_fallback(db, graph, clips, corridors):
    # Eligibility only: a previously validated same-day donor may contain
    # short station connections while remaining overwhelmingly on one line.
    # Physical validity is independently tested by one_transfer_break, search,
    # graph.metrics and the unchanged native whole-train verification.
    if not clips or not corridors:return False
    lens=[];total=0.0
    for e,d,a,b in clips:
        z=graph.edge(e)
        if not z or not graph.track(e,d):return False
        m=abs(b-a)*z[4]
        if not (m>0):return False
        total+=m
        lens.append((e,m))
    if total<=0:return False
    for route in corridors:
        on=sum(m for e,m in lens if graph.mainline(e) and any(k==route for k,_ in operating_lines(db,e)))
        if on>=.99*total and total-on<=5000:return True
    return False

def one_transfer_break(g, clips):
    """Only repair a single illegal transfer in a fully signed contiguous donor."""
    bad=[]; prev=None
    for i,(e,d,a,b) in enumerate(clips):
        x=g.track(e,d)
        if not x or not (0<=a<=1 and 0<=b<=1 and (b>a if d else b<a)):
            return None
        u,v,_,_=x
        if prev:
            pe,pd,pb,pv=prev
            if pe==e:
                if pd!=d or abs(pb-a)>1e-7:return None
            else:
                if pv!=u or abs(pb-int(bool(pd)))>1e-7 or abs(a-int(not d))>1e-7:return None
                if not g.transfer(pe,e,u):
                    bad.append(i)
                    if len(bad)>1:return None
        prev=(e,d,b,v)
    return bad[0] if len(bad)==1 else None

def repair_single_transfer(g, clips, scheduled, clean, *, radii=(1,3,8,16,32), limit=3000):
    i=one_transfer_break(g,clips)
    if i is None:return None,[]
    attempts=[]
    for radius in radii:
        a=max(0,i-radius);b=min(len(clips)-1,i+radius-1)
        l=clips[a];r=clips[b]
        lm=(l[2]+l[3])/2;rm=(r[2]+r[3])/2
        left=[l[0],l[1],l[2],lm];right=[r[0],r[1],rm,r[3]]
        prefix=clips[:a]+[left];suffix=[right]+clips[b+1:]
        pre=g.metrics(prefix,scheduled);post=g.metrics(suffix,scheduled)
        if not pre or not post:continue
        remain=scheduled-pre['time_lower_s']-post['time_lower_s']
        original=sum(g.track(*c[:2])[2]*abs(c[3]-c[2]) for c in clips[a:b+1])
        route=g.search(left,right,min(remain,3600),None,limit,True) if remain>0 else None
        local=g.metrics(route,remain) if route else None
        # Use actual schedule and only a bounded replacement, no looping detours.
        maximum=1.25*original+1000
        total=clean(prefix+route+suffix) if local and local['meters']<=maximum else None
        m=g.metrics(total,scheduled) if total else None
        attempts.append(dict(radius=radius,left_index=a,right_index=b,original_window_m=original,max_window_m=maximum,local_metrics=local,graph_pass=bool(m)))
        if m:return total,attempts
    return None,attempts

def meeting_paths(g,left,right,secs,limit,maxpaths=4,allowed=None):
 # Search from both frontiers using the original direction in the reverse traversal.
 class Scope:
  def __init__(self):
   self.counts=collections.Counter();self.examples={};self.seen=set()
  def __getattr__(self,k):return getattr(g,k)
  def arcs(self,n):
   arcs=g.arcs(n)
   permitted=[x for x in arcs if allowed is None or allowed(x[0])]
   self.counts["line_policy_filtered_arcs"]+=len(arcs)-len(permitted)
   return permitted
  def track(self,e,d):
   if allowed is not None and not allowed(e):
    self.counts["line_policy_filtered_track"]+=1
    return None
   z=g.track(e,d)
   if not z:self.counts["track_or_direction_rejected"]+=1
   return z
  def transfer(self,a,b,n):
   result=g.transfer(a,b,n)
   if result:return True
   self.counts["transfer_rejected"]+=1
   # Sample only unique exact source-node blocked transfers, never change
   # legality. Separate reversals and crossing from missing-label review.
   if a==b:return False
   key=(min(a,b),max(a,b),n)
   if key in self.seen:return False
   self.seen.add(key)
   tags,degree=g.junction(n)
   dot=g.tangent_dot(a,b,n)
   x,y=g.edge(a),g.edge(b)
   if not x or not y or dot is None:return False
   if tags.get("railway") in ("railway_crossing","crossing","diamond_crossing","level_crossing") or tags.get("crossing")=="diamond":kind="crossing_no_transfer"
   elif dot>.5:kind="foldback_rejected"
   elif degree>2 and tags.get("railway")!="switch" and dot<=-.9986295347545738 and g.mainline(a) and g.mainline(b) and x[9].get("ref") and x[9].get("ref")==y[9].get("ref"):
    kind="same_ref_straight_missing_label_candidate"
   else:kind="other_unproved_transfer"
   self.counts[kind]+=1
   # Only a compact set of actionable, map-linked notes for manual/source review.
   if kind not in self.examples:self.examples[kind]=[]
   if len(self.examples[kind])<3:
    self.examples[kind].append(dict(node=n,source_node=g.source_endpoint(n) if hasattr(g,"source_endpoint") else None,ways=[x[5],y[5]],edges=[a,b],tangent_dot=dot,degree=degree))
   return False
 def summary(scope):
  return dict(counts=dict(scope.counts),samples=scope.examples)
 fs,rs=Scope(),Scope()
 a=Reach(fs,dict(left),secs,False,limit)
 b=Reach(rs,dict(right),secs,True,limit)
 lc=collections.defaultdict(list);rc=collections.defaultdict(list)
 for n,e in a.visited:lc[n].append((a.dist[n,e],e))
 for n,e in b.visited:rc[n].append((b.dist[n,e],e))
 meets=[]
 for n in lc.keys()&rc.keys():
  for (va,e),(vb,f) in itertools.product(lc[n],rc[n]):
   if va+vb<=secs and g.transfer(e,f,n):meets.append((va+vb,n,e,f))
 meets.sort()
 def unwind(front,key):
  y=[]
  while key is not None:
   key,c=front.parents[key];y.append(c)
  return y
 res=[];seen=set()
 for cost,n,e,f in meets[:20]:
  c=clean(unwind(a,(n,e))[::-1]+unwind(b,(n,f)))
  if not c:continue
  k=tuple((x[0],x[1],x[2],x[3]) for x in c)
  if k in seen:continue
  seen.add(k);m=g.metrics(c,secs)
  if m:res.append((c,m))
  if len(res)>=maxpaths:break
 return res,{"forward_states":len(a.visited),"reverse_states":len(b.visited),"limited":[a.limited,b.limited],"compatible_meetings":len(meets),**({"frontier_blockers":{"forward":summary(fs),"reverse":summary(rs)}} if not res else {})}

def plan(g,graph,parts,stops,ownership_sidecar=True):
 @functools.lru_cache(None)
 def line(e):
  rows=g.execute("""select j.id,j.name,j.class from line_member l join entity j on j.id=l.line_id
  where l.member_id=? and j.kind='line' and j.class='railway'""",(e,)).fetchall()
  z=graph.edge(e);tag=z[9].get('name') if z else None
  if rows:return sorted(rows,key=lambda x:(x[1]!=tag,x[1]))[0][1]
  return tag if z and z[8] in ('high_speed','conventional') and tag else None
 side=DATA/'research'/'endpoint-ownership-china-osm-202609-v3.sqlite'
 owners=conn(side) if ownership_sidecar and side.exists() else None
 def facility(n):
  if not owners or not n:return None
  r=owners.execute('select distinct place_id from place_endpoint where node_id=? limit 3',(n,)).fetchall()
  if len(r)!=1:return None
  q=g.execute('select name from entity where id=?',(r[0][0],)).fetchone()
  return q[0] if q and q[0] else None
 rows=[];segments=[]
 for i,p in enumerate(parts):
  observed=[]
  for e,d,f,t in p:
   name=line(e)
   if not name:continue
   if not observed or observed[-1]!=name:observed.append(name)
   if rows and rows[-1]['line']==name:
    rows[-1]['last_interval']=i;continue
   info=graph.edge(e)
   owner=facility(info[0 if d else 1]) if info else None
   rows.append({"line":name,"first_interval":i,"last_interval":i,"change_at_facility":owner,
      "near_schedule_bounds":[stops[i][2],stops[i+1][2]],"status":"hypothesis_not_dispatch"})
  segments.append(observed)
 if owners:owners.close()
 for i,r in enumerate(rows):
  r["from"]=r["change_at_facility"] if i else stops[0][2]
  r["to"]=rows[i+1]["change_at_facility"] if i+1<len(rows) else stops[-1][2]
  if not r["from"] or not r["to"]:r["boundary_note"]="unattributed line-change node is not asserted as a station"
 return rows,segments,line

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--mode',choices=('fresh','replay'),default='fresh' if os.environ.get('RS_SINGLE_CASE_OFFICIAL')=='1' else 'replay')
 ap.add_argument('--pack',type=Path,help='Explicit directory must equal current approved formal or explicit old reference')
 ap.add_argument('--verify-map',action='store_true',help='Read and verify exact active formal map then exit')
 ap.add_argument('--current-timetable',action='store_true',help='Use current dated formal timetable read-only; historic fixture remains default')
 ap.add_argument('--old-pack-trial',action='store_true',help='Explicitly run independent fresh search on the official September pack, diagnostics only')
 ap.add_argument('--hint',type=Path,action='append',default=[])
 inputs=ap.add_mutually_exclusive_group(required=False)
 inputs.add_argument('--baseline',type=Path);inputs.add_argument('--case-file',type=Path)
 ap.add_argument('--inventory',type=Path);ap.add_argument('--out',type=Path)
 ap.add_argument('--reverse-call',action='append',default=[],metavar='STOP',help='Test a documented station reversal hypothesis at this booked stop.')
 ap.add_argument('--no-similar-routes',action='store_true',help='Disable automatic archived reference search for comparison.')
 ap.add_argument('--line-plan-only',action='store_true',help='Inspect timetable-to-line routing plan only; no full train verdict or publication.')
 ap.add_argument('--widen-fallback',action='store_true',help='Retry unresolved target windows on all eligible signed track.')
 ap.add_argument('--native',type=Path,default=NATIVE.with_name("single_case_verify_mainline.exe"))
 ap.add_argument('--verify-timeout',type=int,choices=range(30,601),metavar='SECONDS',default=240)

 global CANONICAL
 a=ap.parse_args()
 if not a.verify_map and (not a.out or not (a.case_file or a.baseline)):ap.error('case/baseline and --out required')
 if a.out and (a.out.parent/'STOP').is_file():ap.error('this queue is paused; no train started')
 fresh=a.mode=='fresh'
 policy_file=ROOT.parent/'RailScope-Six-Step-policy.json'
 policy=read(policy_file)
 active=resolve_map(old=a.old_pack_trial,verify=True)
 CANONICAL=active['canonical'];expected=active['sha256'];pack_manifest=read(CANONICAL.parent/'manifest.json')
 def map_stat():
  z=CANONICAL.stat();return (z.st_size,z.st_mtime_ns,z.st_ctime_ns,z.st_ino)
 verified_map_stat=map_stat()
 if a.pack and a.pack.resolve()!=CANONICAL.parent:ap.error('requested pack does not match selected verified map; no fallback')
 if a.verify_map:
  print(json.dumps({k:str(v) if isinstance(v,Path) else v for k,v in active.items()},ensure_ascii=False));return
 if fresh:
  if not a.case_file or a.hint or a.reverse_call or a.line_plan_only:ap.error('fresh requires case-file without replay hints')
  a.no_similar_routes=True;a.widen_fallback=True
 t=time.monotonic();a.out.mkdir()
 log={"steps":[],"formal_writes":0,"mode":a.mode,"old_pack_trial":a.old_pack_trial,"strategy":policy['strategy'],"timetable_db":str(DB),"current_timetable":bool(a.current_timetable),
      "graph":{"canonical":str(CANONICAL),"snapshot": pack_manifest['snapshot'] if pack_manifest else CANONICAL.parent.name,
      "source_file": pack_manifest['source_file'],"map_data_version":active['map_data_version'],"edition_name":active['edition_name'],
      "sha256":expected},
      "program_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
      "verifier_sha256":hashlib.sha256(a.native.read_bytes()).hexdigest()}
 save(a.out/'six_steps.json',log)
 def stage(k,name,**details):
  log["steps"].append(dict(step=k,name=name,elapsed_s=round(time.monotonic()-t,3),**details))
  save(a.out/'six_steps.json',log)
 def derive_and_record_timetable(stops):
  table=[];maps=[];geometry=[]
  with conn(CANONICAL) as line_db,conn(DB) as tt:
   for stop in stops:
    hit=tt.execute('select rail_id from station where id=?',(stop[1],)).fetchone()
    rail=hit[0] if hit else None
    keys=booked_lines(line_db,rail);maps.append(keys);geometry.append(station_centroid(line_db,rail))
    table.append({"station":stop[2],"rail_entity":rail,"lines":sorted(set(keys.values())), "source":"canonical station membership, independent of archived route"})
  modes=classify(stops,maps,geometry)
  stage(1,"先用停站时刻与站线归属判线路",stations=table,timetable_modes=modes,change_call_candidates=change_call_candidates(modes),
        evidence="timetable calls and time feasibility + canonical station Line IDs, independent of archived geometry")
  stage(2,"先定线路候选主表，同线连续合并",rows=blocks(modes),
        rule="standalone station timetable evidence first; no new row merely because the train calls at a stop")
  if a.line_plan_only:
   print(json.dumps({"run":x["run"],"day":x["day"],"diagnostic_only":True,"timetable_modes":modes},ensure_ascii=False),flush=True)
  return modes
 def verify(path):
  r=subprocess.run([str(a.native),str(CANONICAL),str(DB),str(path)],capture_output=True,text=True,encoding='utf8',timeout=a.verify_timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  if r.returncode:raise RuntimeError(r.stderr[-3000:])
  v=json.loads(r.stdout)
  assert (v["run"],v["day"])==(x["run"],x["day"]) and len(v["legs"])==len(st)-1 and len(v["joins"])==len(st)-2
  return v
 def proof_identity(path):
  # The original canonical digest was fully checked at entry; every same-run
  # proof use additionally re-resolves its signed receipt and exact file stat.
  now=resolve_map(old=a.old_pack_trial,verify=False)
  stat=map_stat();native_sha=hashlib.sha256(a.native.read_bytes()).hexdigest()
  assert now['canonical']==CANONICAL and now['sha256']==expected and stat==verified_map_stat
  assert native_sha==log['verifier_sha256']
  with conn(DB) as tt:
   rows=tt.execute("""select s.seq,s.station,t.name,s.arrival,s.departure,t.rail_id,r.code
    from run r join stop s on s.run=r.id join station t on t.id=s.station
    where r.id=? and r.day=? and r.record='dated_plan' order by s.seq""",(x['run'],x['day'])).fetchall()
  assert [list(z[:5]) for z in rows]==[list(z) for z in st]
  return dict(proposal_sha=hashlib.sha256(path.read_bytes()).hexdigest(),map_sha=expected,map_stat=stat,
    native_sha=native_sha,clock_signature=hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode('utf8')).hexdigest(),
    run=x['run'],day=x['day'])
 if a.baseline:
  baseline_input=a.baseline/'proposal.json'
  if not baseline_input.exists():baseline_input=a.baseline/'input_proposal.json'
  x=read(baseline_input);old=read(a.baseline/'whole_context.json')
  hist=read(a.inventory);st=hist["stops"]
  assert (x['run'],x['day'])==(hist['run'],hist['day'])==(old['run'],old['day'])
  if a.current_timetable:
   with conn(DB) as tt:
    current=tt.execute("select s.seq,s.station,t.name,s.arrival,s.departure from run r join stop s on s.run=r.id join station t on t.id=s.station where r.id=? and r.day=? and r.record='dated_plan' order by s.seq",(x['run'],x['day'])).fetchall()
   assert [list(y) for y in current]==[list(y) for y in st], "current timetable changed since preserved baseline; start a fresh exact-date case"
  old=verify(baseline_input)
  save(a.out/'replayed_baseline_on_active_map.json',old)
  log.update(run=x['run'],day=x['day'])
  timetable_modes=derive_and_record_timetable(st)
  if a.line_plan_only:return
 else:
  x=read(a.case_file)
  with conn(DB) as tt,conn(DATA/'research'/'research.sqlite') as ref:
   st=tt.execute("""select s.seq,s.station,t.name,s.arrival,s.departure
   from run r join stop s on s.run=r.id join station t on t.id=s.station
   where r.id=? and r.day=? and r.record='dated_plan' order by s.seq""",(x['run'],x['day'])).fetchall()
   assert len(st)>=2,"exact train and day not in frozen timetable"
   log.update(run=x['run'],day=x['day'])
   timetable_modes=derive_and_record_timetable(st)
   if a.line_plan_only:return
   pairs=[(u[1],v[1]) for u,v in zip(st,st[1:])]
   own=ref.execute("""select l.origin,l.destination,l.edges from run r join corridor c on c.id=r.corridor
   join json_each(c.parts) j join leg l on l.id=j.value where r.id=? and r.day=?
   order by cast(j.key as integer)""",(x['run'],x['day'])).fetchall()
   if fresh:
    clips=[[] for _ in pairs];sources=['empty_fresh_no_archived_geometry']*len(pairs)
   elif [(u,v) for u,v,_ in own]==pairs:
    clips=[json.loads(z) if z else [] for _,_,z in own];sources=['own_exact_dated']*len(pairs)
   else:
    clips=[];sources=[]
    for u,v in pairs:
     hit=ref.execute(SQL,(u,v,x['day'])).fetchone()
     source='same_date_verified_donor'
     if not hit:
      hit=ref.execute('select edges,id from leg where origin=? and destination=? and json_array_length(edges)>0 order by id limit 1',(u,v)).fetchone();source='archived_candidate'
     sources.append(source if hit else 'missing')
     clips.append(json.loads(hit[0]) if hit else [])
  x["legs"]=[{"clips":z} for z in clips]
  f=a.out/'baseline_replay_proposal.json';save(f,x);old=verify(f)
  save(a.out/'baseline_replay_verdict.json',old)
  save(a.out/'inventory.json',dict(day=x["day"],run=x["run"],stops=st,sources=sources))
 assert len(st)==len(x['legs'])+1 and len(old['legs'])==len(x['legs'])
 log.update(run=x['run'],day=x['day'])
 hints=[read(q) for q in a.hint];assert all((q['run'],q['day'])==(x['run'],x['day']) for q in hints)
 original=[z['clips'] for z in x['legs']];parts=[clean(z) for z in original]
 bad={r["index"] for r in old["legs"] if not r["strict"]}
 seams={r["stop_seq"] for r in old["joins"] if not r["same_port_and_supported"]}
 known_turns={j["stop_seq"] for j in old["joins"] if j.get("movement")=="scheduled_same_berth_reversal"}
 requested_turns=set()
 for name in a.reverse_call:
  found=[i for i in range(1,len(st)-1) if name in (st[i][1],st[i][2])]
  if len(found)!=1:raise ValueError("reversal stop must identify one intermediate booked call: "+name)
  requested_turns.add(found[0])
 focus=sorted(bad|{i for k in seams|requested_turns for i in (k-1,k) if 0<=i<len(parts)})
 with conn(CANONICAL) as db,conn(DB) as tt:
  graph=SixStepGraph(db)
  rows,segments,line=plan(db,graph,parts,st,ownership_sidecar=not fresh)
  @functools.lru_cache(None)
  def raw(e):
   z=graph.edge(e);return z[5] if z else None
  @functools.lru_cache(None)
  def node_desc(n):
   q=db.execute('select source_ref,longitude,latitude from node where id=?',(n,)).fetchone();return list(q) if q else None
  def explain(c,k,side):
   e,d,f=c
   return {"cut":[e,d,f],"way":raw(e),"line_hypothesis":line(e),"stop":st[k][2],"provenance":side}
  # Build station port sets, including the neighboring leg's signed cut on both
  # sides. The direction belongs to the forward train, also on the reverse frontier.
  exact=[{} for _ in st]
  for i,cs in enumerate(parts):
   if not cs:continue
   for k,z,src in ((i,chain_cuts(cs,False),"stored_departure"),(i+1,chain_cuts(cs,True),"stored_arrival")):
    if graph.track(z[0],z[1]):
     exact[k][z]=src if z not in exact[k] else "both_dated_sides"
  # Reopen the actual mapped station ports at unresolved joins during replay.
  # Good native station seams remain protected by add().
  if fresh or focus:
   reopened=set(range(len(st))) if fresh else {k for i in focus for k in (i,i+1)}-({j["stop_seq"] for j in old["joins"] if j["same_port_and_supported"]})
   with conn(DB) as timetable:
    for k,s in enumerate(st):
     if k not in reopened:continue
     hit=timetable.execute('select rail_id from station where id=?',(s[1],)).fetchone()
     if not hit or not hit[0]:continue
     for rel,source,node,arr,dep in mapped_stop_ports(graph,hit[0]):
      exact[k].setdefault(end(arr),'mapped_train_stop:'+source)
      exact[k].setdefault(sig(dep),'mapped_train_stop:'+source)
     for port,evidence in boundary_candidates(graph,hit[0]):
      exact[k].setdefault(port,evidence)
  auto=[]
  indexed_receipt=dict(enabled=False,covered_legs=[],fallback_legs=[],elapsed_s=0)
  if focus and not a.no_similar_routes:
   with conn(DATA/'research'/'research.sqlite') as ref:
    tick=time.monotonic()
    # Current-map/native signed anchors are the first deterministic lookup.
    # The legacy dated donor scan is only necessary for not-covered legs.
    hit=ref.execute("select code from run where id=? and day=? and record='dated_plan'",(x['run'],x['day'])).fetchone()
    fast=collect_indexed(ref,x['run'],x['day'],st,focus,clean,expected,log['verifier_sha256'],hit[0]) if hit and not a.old_pack_trial else []
    covered=set()
    for q in fast:
     k=q["index"];mode=timetable_modes[k];cc=q["clips"];at,dt=st[k+1][3],st[k][4]
     if at is None or dt is None or at<=dt or mode["mode"]=="clock_review":continue
     if mode["mode"]=="same_line" and not signed_route_follows_line(db,graph,cc,mode["shared_line_ids"]):continue
     old_seams={j['stop_seq'] for j in old['joins'] if j['same_port_and_supported']}
     if k in old_seams and (not parts[k] or sig(cc[0])!=sig(parts[k][0])):continue
     if k+1 in old_seams and (not parts[k] or end(cc[-1])!=end(parts[k][-1])):continue
     # Do not suppress legacy alternatives for freight or uncertain high-speed
     # conventional donors. Such paths still remain candidates for review.
     if any((graph.edge(e) or (None,)*9+({},))[9].get('railway:traffic_mode')=='freight' for e,_,_,_ in cc):continue
     if graph.metrics(cc,at-dt):covered.add(k)
    remaining=sorted(set(focus)-covered)
    auto=fast+(find_similar_routes(ref,x['run'],x['day'],st,remaining,clean) if remaining else [])
    indexed_receipt=dict(enabled=bool(hit and not a.old_pack_trial),current_signed_options=len(fast),covered_legs=sorted(covered),fallback_legs=remaining,elapsed_s=round(time.monotonic()-tick,3))
  reuse_records=[]
  auto_ports=[]
  for q in auto:
   k=q["index"];reference=q["reference"];cc=q["clips"]
   at,dt=st[k+1][3],st[k][4]
   mode=timetable_modes[k]
   adheres=mode["mode"]!="same_line" or signed_route_follows_line(db,graph,cc,mode["shared_line_ids"])
   metric=graph.metrics(cc,at-dt) if adheres and at is not None and dt is not None and at>dt else None
   record=dict(leg=k,**reference,follows_timetable_line=adheres,graph_screen_pass=bool(metric),candidate_only=True)
   reuse_records.append(record)
   if metric:
    # Passed outer cuts are pinned; donor boundaries may seed unverified inner calls.
    for j,z in ((k,sig(cc[0])),(k+1,end(cc[-1]))):
     exact[j].setdefault(z,"verified_donor_stop_cut")
    auto_ports.append((k,cc,metric,reference))
  # A previously certified donor can contain just one now-illegal transfer.
  # Locate that exact defect and replace a bounded local window, retaining signed
  # outer cuts, rather than discarding hundreds of otherwise valid clips.
  # Search only missing legs lacking an already legal donor; cap per train.
  repaired_legs=set()
  covered={k for k,cc,metric,ref in auto_ports}
  for q in auto:
   k=q["index"];cc=q["clips"];reference=q["reference"]
   if k not in bad or k in covered or k in repaired_legs or len(repaired_legs)>=3:continue
   if len(cc)<2 or one_transfer_break(graph,cc) is None:continue
   at,dt=st[k+1][3],st[k][4]
   if at is None or dt is None or at<=dt:continue
   mode=timetable_modes[k]
   if mode["mode"]=="same_line" and not (signed_route_follows_line(db,graph,cc,mode["shared_line_ids"]) or (a.widen_fallback and reference.get("donor_day")==x["day"] and donor_line_fallback(db,graph,cc,mode["shared_line_ids"]))):continue
   repaired_legs.add(k)
   route,attempts=repair_single_transfer(graph,cc,at-dt,clean)
   if route and mode["mode"]=="same_line" and not (signed_route_follows_line(db,graph,route,mode["shared_line_ids"]) or (a.widen_fallback and reference.get("donor_day")==x["day"] and donor_line_fallback(db,graph,route,mode["shared_line_ids"]))):route=None
   metric=graph.metrics(route,at-dt) if route else None
   proof=dict(reference,local_signed_repair=True,local_repair_attempts=attempts)
   reuse_records.append(dict(leg=k,**proof,graph_screen_pass=bool(metric),candidate_only=True))
   if metric:
    for j,z in ((k,sig(route[0])),(k+1,end(route[-1]))):
     exact[j].setdefault(z,"verified_donor_stop_cut")
    auto_ports.append((k,route,metric,proof))
  for h in hints:
   for q in h["options"]:
    k=q["index"];assert 0<=k<len(parts)
    pp=clean(q["clips"]);assert pp
    for j,z in ((k,sig(pp[0])),(k+1,end(pp[-1]))):
     if graph.track(z[0],z[1]):exact[j].setdefault(z,"similar_verified_corridor_passenger_cut")
  # A missing geometry row is not a missing railway. Seed only the required
  # arrival/departure side with signed same-day passenger references.
  if focus and not fresh:
   with conn(DATA/'research'/'research.sqlite') as formal:
    for i in focus:
     for j,arrive in ((i,False),(i+1,True)):
      if exact[j]:continue
      for cut,code in signed_contacts(formal,st[j][1],x['day'],arrive).items():
       if graph.track(cut[0],cut[1]):
        exact[j].setdefault(cut,"same_day_station_arrival:"+code if arrive else "same_day_station_departure:"+code)
  bounds=[]
  for i in focus:
   a0,b0=(chain_cuts(parts[i],False),chain_cuts(parts[i],True)) if parts[i] else (None,None)
   bounds.append({"leg":i,"scope":[st[i][2],st[i+1][2]],
      "previous_reliable_stop":st[max(0,i-1)][2],"next_reliable_stop":st[min(len(st)-1,i+2)][2],
      "upper":[explain(z,i,s) for z,s in exact[i].items()],
      "lower":[explain(z,i+1,s) for z,s in exact[i+1].items()],
      "initial_route_lines":segments[i],"original_boundary":{"departure":a0,"arrival":b0}})
  stage(3,"以车站有向端口集合设双边界",windows=bounds,archived_rows_for_comparison=rows,failed_station_joins=sorted(seams),similar_route_proofs=[h["proof"] for h in hints],automatic_similar_routes=reuse_records,indexed_reuse=indexed_receipt)
  options=[];serial=itertools.count()
  early_reject=[];reuse_locked=set()
  certified_seams={j['stop_seq'] for j in old['joins'] if j['same_port_and_supported']}
  def same_cut(a,b):
   return a[:2]==b[:2] and abs(a[2]-b[2])<1e-9
  def add(k,clips,penalty,origin,metrics=None,reference=None):
   if k in reuse_locked:return
   if not clips and origin!="seed":return
   if origin!="seed":
    # A new local path may not silently move either landing already certified
    # by the independent whole-train gate. Unverified seams remain searchable.
    hold=[]
    if k in certified_seams and not same_cut(sig(clips[0]),sig(parts[k][0])):hold.append(k)
    if k+1 in certified_seams and not same_cut(end(clips[-1]),end(parts[k][-1])):hold.append(k+1)
    if hold:
     early_reject.append(dict(leg=k,source=origin,would_move_certified_stop_port=hold))
     return
   label=tuple((x[0],x[1],round(x[2],7),round(x[3],7)) for x in clips)
   if label in [p["signature"] for p in options[k]] and origin!="seed":return
   options[k].append(dict(signature=label,clips=clips,score=penalty,source=origin,metrics=metrics,reference=reference))
  for i,cs in enumerate(parts):
   options.append([])
   add(i,cs,0 if i not in bad else 45,"seed",old['legs'][i].get('time_lower_s'))
  original_options=[v.copy() for v in options]
  reports=[];changed_blocks=[]
  for k,cc,metric,ref in auto_ports:
   main=all(graph.mainline(cl[0]) for cl in cc)
   same=ref["donor_day"]==x["day"]
   through=bool(ref["extra_donor_stops_not_added"])
   # Existing passing legs remain cheapest, followed by verified mainline.
   # Other signed reference paths are legitimate alternatives.
   add(k,cc,(6 if main else 9)+(0 if same else 2)+(1 if through else 0),"automatic_verified_similar_route",metric,ref)
  for h in hints:
   for q in h["options"]:
    k=q["index"];cc=clean(q["clips"])
    scheduled=st[k+1][3]-st[k][4]
    metric=graph.metrics(cc,scheduled)
    if metric:add(k,cc,7,"matched_reference_plus_physical_search",metric)
    reports.append({"leg":k,"tier":"dated_similar_route_hint_checked_against_target_ports",
      "found":int(bool(metric)),"candidate_metrics":[metric] if metric else []})
  def sec(i):
   at,dt=st[i+1][3],st[i][4]
   return at-dt if at is not None and dt is not None else 0
  def preferred_ports(i,limit=7):
   o=exact[i]
   if fresh:
    return sorted(o.items(),key=lambda p:(not p[1].startswith("mapped_train_stop:"),p[1],p[0]))[:limit]
   return sorted(o.items(),key=lambda p: ({"both_dated_sides":0,"stored_arrival":1,"stored_departure":1,"verified_donor_stop_cut":2}.get(p[1],3 if p[1].startswith("mapped_train_stop:") else 4),p[0]))[:limit]
  def attempt(i,tier,limit):
   if not should_expand(timetable_modes[i]) and not fresh:return
   if timetable_modes[i]["mode"]=="clock_review":return
   port_limit=24 if fresh and limit>=1850 else 7
   l,r=preferred_ports(i,port_limit),preferred_ports(i+1,port_limit)
   if not l or not r or sec(i)<=0:
    reports.append(dict(leg=i,tier=tier,status="passenger_stop_boundary_not_proven"));return
   r1,m=meeting_paths(graph,l,r,sec(i),limit)
   reports.append(dict(leg=i,tier=tier,upper=len(l),lower=len(r),runtime_limit_s=sec(i),
      **m,found=len(r1),candidate_metrics=[z for _,z in r1]))
   for clips,metric in r1:
    add(i,clips,8 if i in bad else 12,"two_frontier_search",metric)
  # A deterministic native preflight can replace only bounded contiguous
  # current-signed exact-cut blocks. No source timetable, line assumption or
  # port tolerance is inherited. Preserve all previously certified legs/seams.
  reuse_identity=None;reuse_verdict=None
  reuse_whole_verified=False
  reuse_preflight=dict(trial_legs=[],native_locked=[],status="not_attempted")
  if indexed_receipt["enabled"]:
   def safe_reuse(i,q):
    if not (q.get("reference") or {}).get("current_signed"):return True
    # Even signed donors are not used to prune uncertain long high-speed or
    # freight detours. Independently booked same-line evidence is required.
    hs=0.
    for e,di,x1,x2 in q["clips"]:
     z=graph.edge(e)
     if not z or z[9].get("railway:traffic_mode")=="freight":return False
     if z[8]=="high_speed":hs+=z[4]*abs(x1-x2)
    source=(q.get("reference") or {}).get("donor_code","").upper()
    return hs<=3000 or (source[:1] in ("G","D","C") and timetable_modes[i]["mode"]=="same_line")
   safe_opts=[[q for q in row if safe_reuse(i,q)] for i,row in enumerate(options)]
   trial=choose_preflight_blocks(safe_opts,set(focus))
   if trial:
    reuse_preflight["trial_legs"]=sorted(trial)
    path=a.out/'indexed_reuse_preflight_proposal.json'
    save(path,dict(day=x['day'],run=x['run'],legs=[{"clips":trial[i]["clips"] if i in trial else c} for i,c in enumerate(parts)]))
    try:
     before=proof_identity(path)
     verdict=verify(path)
     save(a.out/'indexed_reuse_preflight_verdict.json',verdict)
     after=proof_identity(path)
     if before!=after:raise RuntimeError('native preflight inputs changed during verification')
     prior_legs={q['index'] for q in old['legs'] if q['strict']}
     new_legs={q['index'] for q in verdict['legs'] if q['strict']}
     prior_seams={q['stop_seq'] for q in old['joins'] if q['same_port_and_supported']}
     new_seams={q['stop_seq'] for q in verdict['joins'] if q['same_port_and_supported']}
     if prior_legs<=new_legs and prior_seams<=new_seams:
      reuse_locked=native_reuse_locks(trial,verdict)
      direct_locks=sorted(reuse_locked)
      # If this exact complete target chain passed, the unchanged seed
      # neighbors are independently proven too. Do not re-search them.
      reuse_whole_verified=whole_native_verified(verdict,len(parts))
      if reuse_whole_verified:
       reuse_locked=set(focus);reuse_identity=after;reuse_verdict=verdict
      reuse_preflight.update(direct_native_locks=direct_locks,whole_preflight_pass=reuse_whole_verified)
     for i in reuse_locked:
      options[i]=[trial[i] if i in trial else next(q for q in options[i] if q['source']=="seed")]
     reuse_preflight.update(status="independent_native_checked",native_locked=sorted(reuse_locked))
    except (RuntimeError,ValueError,AssertionError,OSError,sqlite3.Error,subprocess.SubprocessError) as exc:
     reuse_preflight.update(status="native_preflight_failed_fallback",detail=str(exc)[:500])
  reversal_runs=[]
  # A failed joint with independently valid approaches and a booked positive
  # dwell is eligible for a same-berth turn hypothesis, never automatic approval.
  automatic_turns={k for k in seams if 0<k<len(st)-1 and k-1 not in bad and k not in bad
      and parts[k-1] and parts[k] and st[k][3] is not None and st[k][4] is not None and st[k][4]>st[k][3]}
  with conn(DATA/'research'/'research.sqlite') as formal:
   for k in sorted((requested_turns|automatic_turns) & seams):
    if k-1 in reuse_locked and k in reuse_locked:continue
    arrivals=signed_contacts(formal,st[k][1],x['day'],True)
    departures=signed_contacts(formal,st[k][1],x['day'],False)
    if parts[k-1]:arrivals.setdefault(end(parts[k-1][-1]),"target_saved_arrival_cut")
    if parts[k]:departures.setdefault(sig(parts[k][0]),"target_saved_departure_cut")
    arr,dep=st[k][3:5];dwell=dep-arr if arr is not None and dep is not None else 0
    left=preferred_ports(k-1);right=preferred_ports(k+1)
    if k-1 in certified_seams:left=[(sig(parts[k-1][0]),"certified_outer_departure")]
    if k+1 in certified_seams:right=[(end(parts[k][-1]),"certified_outer_arrival")]
    matches,tr=verified_joint_candidates(graph,left,right,arrivals,departures,dwell,sec(k-1),sec(k))
    reversal_runs.append(dict(stop_seq=k,station=st[k][2],dwell_seconds=dwell,automatic_hypothesis=k in automatic_turns and k not in requested_turns,**tr))
    for l,rr,proof in matches:
     ref=dict(kind="scheduled_same_berth_reversal_hypothesis",stop_seq=k,station=st[k][2],**proof)
     add(k-1,clean(l),6,"joint_reversal_arrival",graph.metrics(clean(l),sec(k-1)),ref)
     add(k,clean(rr),6,"joint_reversal_departure",graph.metrics(clean(rr),sec(k)),ref)
  station_approaches=[]
  with conn(DATA/'research'/'research.sqlite') as formal:
   for q in change_call_candidates(timetable_modes):
    k=q["stop_seq"]
    if k not in seams or k in requested_turns or not parts[k-1] or not parts[k]:continue
    if k-1 in reuse_locked and k in reuse_locked:continue
    aa=signed_contacts(formal,st[k][1],x['day'],True)
    bb=signed_contacts(formal,st[k][1],x['day'],False)
    pairs,tr=local_through_candidates(graph,parts[k-1],parts[k],aa,bb,sec(k-1),sec(k))
    station_approaches.append(dict(**q,**tr))
    for left,right,proof in pairs:
     left,right=clean(left),clean(right)
     if not left or not right:continue
     lm,rm=graph.metrics(left,sec(k-1)),graph.metrics(right,sec(k))
     if not lm or not rm:continue
     ref=dict(kind="line_change_station_approach",station=st[k][2],**proof)
     add(k-1,left,7,"same_berth_transfer_arrival",lm,ref)
     add(k,right,7,"same_berth_transfer_departure",rm,ref)
  # Do not commit a local mainline path whose different station cuts would
  # prevent joining the rest of the train. Such paths still enter joint choice.
  main_trial={}
  for i in focus:
   if i in reuse_locked or sec(i)<=0:continue
   left,right=preferred_ports(i),preferred_ports(i+1)
   spec=timetable_modes[i]
   if spec["mode"]=="clock_review":
    reports.append(dict(leg=i,tier="clock_review",found=0));continue
   alts=[]
   if spec["mode"]=="same_line":
    anchors={cut[0] for cut,_ in left+right}
    for route_id in spec["shared_line_ids"][:4]:
     got,m=meeting_paths(graph,left,right,sec(i),1750,allowed=line_predicate(db,graph,route_id,anchors))
     reports.append(dict(leg=i,tier="scheduled_same_line_mainline_only",line_id=route_id,**m,found=len(got)))
     alts.extend(got)
   else:
    alts,m=meeting_paths(graph,left,right,sec(i),1050,allowed=graph.mainline)
    reports.append(dict(leg=i,tier="mainline_probe_for_transition_or_unknown_line",**m,found=len(alts)))
   for clips,metric in alts:
    add(i,clips,5,"mainline_first",metric)
   if i in bad and parts[i]:
    same=[q for q in options[i] if q["source"]=="mainline_first"
          and sig(q["clips"][0])==sig(parts[i][0]) and end(q["clips"][-1])==end(parts[i][-1])]
    if same:main_trial[i]=same[0]
  locked=set(reuse_locked)
  if main_trial:
   path=a.out/'mainline_first_proposal.json'
   save(path,dict(day=x['day'],run=x['run'],legs=[{"clips":main_trial.get(i,{"clips":c})["clips"]} for i,c in enumerate(parts)]))
   verdict=verify(path)
   for i in main_trial:
    if verdict["legs"][i]["strict"]:
     locked.add(i)
     options[i]=[main_trial[i]]
  for i in focus:
   if i not in locked and (not fresh or not any(q["source"]=="mainline_first" for q in options[i])):attempt(i,"all_operating_passenger_compatible_track",1050)
  for i in sorted(locked):reports.append(dict(leg=i,tier="indexed_native_preflight_pruned_other_options" if i in reuse_locked else "verified_mainline_pruned_other_options"))
  for i in focus:
   if timetable_modes[i]["mode"]=="same_line" and i not in locked:
    reports.append(dict(leg=i,tier="preserve_line_and_review_fixed_station_access_or_map_gap"))
  # If the inner splice stays unresolved, widen to the previous and next
  # reliable stops. Search both outer legs, retaining every scheduled stop.
  widen=sorted({j for i in focus if not any(t['source']!="seed" for t in options[i])
             for j in (i-1,i+1) if 0<=j<len(parts)} | {j for k in seams for j in (k-2,k+1) if 0<=j<len(parts)})
  if reuse_whole_verified:widen=[]
  for j in widen:
   if j not in locked and not any(t['source']!="seed" for t in options[j]):attempt(j,"widen_previous_or_next_stop_keep_intermediate_calls",1850)
  if a.widen_fallback:
   for j in sorted(bad-locked):
    # A cheap primary search is not a prohibition on branches, crossovers or station tracks.
    # Run the fallback even when a primary graph candidate exists but lacked an independent pass.
    attempt(j,"expanded_all_eligible_track_fallback",9000)
  joint_berth_trials=[]
  if fresh or seams:
   def paths_for(i):
    return [q for q in options[i] if q["clips"]]
   def candidate_join(x,y):
    a1,b1=x[-1],y[0]
    return end(a1)==sig(b1) or bool(graph.metrics([a1,b1],86400))
   def side_search(i,left,right):
    if not left or not right or sec(i)<=0:return []
    mode=timetable_modes[i]
    if mode['mode']=='clock_review':return []
    anchors={t[0] for t,_ in left+right}
    if mode['mode']=='same_line':
     for ident in mode['shared_line_ids'][:4]:
      out,_=meeting_paths(graph,left,right,sec(i),3300,maxpaths=2,allowed=line_predicate(db,graph,ident,anchors))
      if out:return out
    out,_=meeting_paths(graph,left,right,sec(i),7500,maxpaths=2)
    return out
   for k in range(1,len(st)-1):
    if k-1 in reuse_locked and k in reuse_locked:continue
    if not fresh and k not in seams:continue
    prev,nxt=paths_for(k-1),paths_for(k)
    if not prev or not nxt:continue
    if fresh and any(candidate_join(x["clips"],y["clips"]) for x,y in itertools.product(prev,nxt)):continue
    if not fresh and any(end(x["clips"][-1])==sig(y["clips"][0]) and x["source"]!="seed" and y["source"]!="seed" for x,y in itertools.product(prev,nxt)):continue
    left_set={end(x["clips"][-1]):x for x in prev}
    right_set={sig(x["clips"][0]):x for x in nxt}
    anchors=list(dict.fromkeys([*left_set,*right_set,*(z for z,_ in preferred_ports(k,24))]))
    left_outer=list(dict.fromkeys([*(sig(x["clips"][0]) for x in prev),*(z for z,_ in preferred_ports(k-1,24))]))
    right_outer=list(dict.fromkeys([*(end(x["clips"][-1]) for x in nxt),*(z for z,_ in preferred_ports(k+1,24))]))
    # Do not let the cheapest frontier path change a certified outer berth.
    if k-1 in certified_seams:left_outer=[sig(parts[k-1][0])]
    if k+1 in certified_seams:right_outer=[end(parts[k][-1])]
    trace=dict(stop_seq=k,station=st[k][2],left_alternatives=len(prev),right_alternatives=len(nxt),attempts=[],matched=0)
    for port in anchors[:10]:
     one=[(port,"fixed_common_signed_berth")]
     l1=[(left_set[port]["clips"],left_set[port]["metrics"])] if port in left_set else side_search(k-1,[(z,"outer_departure") for z in left_outer],one)
     if not l1:
      trace["attempts"].append(dict(port=port,arrivals=0,departures=None));continue
     r1=[(right_set[port]["clips"],right_set[port]["metrics"])] if port in right_set else side_search(k,one,[(z,"outer_arrival") for z in right_outer])
     trace["attempts"].append(dict(port=port,arrivals=len(l1),departures=len(r1)))
     matches=[(l,r) for l,r in itertools.product(l1,r1) if candidate_join(l[0],r[0])]
     if not matches:continue
     trace["matched"]+=len(matches)
     for (l,lm),(r,rm) in matches:
      add(k-1,l,6,"joint_common_berth_arrival",lm)
      add(k,r,6,"joint_common_berth_departure",rm)
     if trace["matched"]>=2:break
    joint_berth_trials.append(trace)
  stage(4,"按底层有向轨道从两侧搜索并扩大窗口",searches=reports,
        inspected_intervals=len({r["leg"] for r in reports}),widened_intervals=[j for j in widen if fresh or should_expand(timetable_modes[j])],station_reversal_trials=reversal_runs,station_change_approaches=station_approaches, fresh_joint_berth_trials=joint_berth_trials,indexed_reuse_preflight=reuse_preflight,
        notes=["both frontier branches are bounded and recorded; no automatic direction edits",
        "motion across a station keeps all scheduled station stops"])
  metrics=[]
  for i,arr in enumerate(options):
   for q in arr:
    if q["source"]!="seed":
     m=graph.metrics(q["clips"],sec(i))
     if not m:q["score"]+=200
     metrics.append(dict(leg=i,status="graph_time_direction_and_topology_pass" if m else "hold",
       source=q["source"],reference=q["reference"],length_m=None if not m else m["meters"],budget_s=sec(i),lower_s=None if not m else m["time_lower_s"],
       departure=raw(q["clips"][0][0]),arrival=raw(q["clips"][-1][0])))
  stage(5,"候选筛选：停站、真实接续、方向和运行时分",alternatives=metrics,
        rejected_due_to_certified_port=early_reject,seeded_invalid_before_native=sorted(bad),method="new choices checked separately against physical graph; all choices still subject to independent native")
  # Choose a globally consistent chain; any unverified seam remains in the
  # model explicitly, never smoothed into a fictional track connection.
  def join(x,y,k):
   if not x or not y:return False
   ac,bc=x[-1],y[0]
   if end(ac)==sig(bc):return True
   if k in requested_turns|automatic_turns|known_turns:
    aa,dd=st[k][3:5]
    if aa is not None and dd is not None and supports_turn(graph,end(ac),sig(bc),dd-aa):return True
   return bool(graph.metrics([ac,bc],86400))
  assert all(options), "whole train has an unresolved interval with no candidate"
  dp=[(q["score"],[q]) for q in options[0]]
  for i,variants in enumerate(options[1:],1):
   nxt=[]
   for q in variants:
    score,chain=min(((sc+q["score"]+(0 if join(ch[-1]["clips"],q["clips"],i) else 170),ch) for sc,ch in dp),key=lambda v:v[0])
    nxt.append((score,[*chain,q]))
   dp=nxt
  _,winner=min(dp,key=lambda v:v[0]);pro=dict(day=x['day'],run=x['run'],legs=[{'clips':q["clips"]} for q in winner])
  save(a.out/'proposal.json',pro)
  updated_rows,_,_=plan(db,graph,[q['clips'] for q in winner],st,ownership_sidecar=not fresh)
  dangling=[i+1 for i in range(len(winner)-1) if not join(winner[i]["clips"],winner[i+1]["clips"],i+1)]
 # An identical signed proposal need not reopen and replay the whole graph twice.
 # Only same-invocation read-only baseline replay is eligible for this shortcut.
 initial_native_proof_source="independent_final_native"
 reuse_exact=False
 if reuse_identity is not None:
  try:reuse_exact=same_run_proof_eligible(reuse_identity,proof_identity(a.out/'proposal.json'),reuse_verdict,len(parts))
  except (RuntimeError,ValueError,AssertionError,OSError,sqlite3.Error):pass
 if reuse_exact:
  rv=reuse_verdict;initial_native_proof_source="same_invocation_identical_preflight_native"
 elif a.case_file and pro['legs']==x['legs']:
  rv=old;initial_native_proof_source="same_invocation_identical_baseline_native"
 else:rv=verify(a.out/'proposal.json')
 retry=[]
 # The graph screen is not the verdict. If the fastest non-mainline
 # candidate fails native, try the other independent variants when they
 # retain the same independently checked adjacent station cuts.
 def good_legs(v):return {x["index"] for x in v["legs"] if x["strict"]}
 def good_joins(v):return {x["stop_seq"] for x in v["joins"] if x["same_port_and_supported"]}
 for i in sorted(bad-good_legs(rv)):
  current=winner[i]
  if not current["clips"]:continue
  start,finish=sig(current["clips"][0]),end(current["clips"][-1])
  siblings=[q for q in sorted(options[i],key=lambda z:z["score"]) if q["clips"] and q["signature"]!=current["signature"] and sig(q["clips"][0])==start and end(q["clips"][-1])==finish]
  for j,q in enumerate(siblings[:3]):
   trial=dict(pro);trial["legs"]=pro["legs"].copy();trial["legs"][i]={"clips":q["clips"]}
   path=a.out/f'fallback-{i}-{j}.json';save(path,trial)
   other=verify(path)
   ok=i in good_legs(other) and good_legs(rv)<=good_legs(other) and good_joins(rv)<=good_joins(other)
   retry.append(dict(leg=i,source=q["source"],accepted=ok,reason=other["legs"][i]["reason"]))
   if ok:
    rv,pro=other,trial
    winner[i]=q
    break
 if any(t["accepted"] for t in retry):
  save(a.out/'proposal.json',pro)
  with conn(CANONICAL) as verify_graph:
   updated_rows,_,_=plan(verify_graph,SixStepGraph(verify_graph),[q["clips"] for q in winner],st)
 multi_trials=[]
 # The initial graph pass can choose different parallel tracks at consecutive
 # stops. Preserve the already native-verified arrival/departure on one side
 # and propagate exact stop cuts over up to three scheduled legs. Every
 # attempted splice is independently rechecked by the unmodified native gate.
 if a.widen_fallback and all(q["strict"] for q in rv["legs"]) and not rv["station_seams_compatible"]:
  windows=[{"leg":i,"upper":[{"cut":z} for z in exact[i]],"lower":[{"cut":z} for z in exact[i+1]]} for i in range(len(pro["legs"]))]
  for k in sorted(set(range(1,len(pro["legs"])))-good_joins(rv))[:3]:
   if k in good_joins(rv):continue
   with conn(CANONICAL) as local_db:
    local_graph=SixStepGraph(local_db)
    for j,(first,last,paths,trace) in enumerate(candidate_chains(local_graph,pro,rv,windows,k,max_legs=3)):
     trial=dict(pro);trial["legs"]=pro["legs"].copy()
     trial["legs"][first:last+1]=[{"clips":z} for z in paths]
     path=a.out/f'multistop-{k}-{j}.json';save(path,trial)
     other=verify(path)
     ok=k in good_joins(other) and good_legs(rv)<=good_legs(other) and good_joins(rv)<=good_joins(other)
     multi_trials.append(dict(seam=k,first=first,last=last,accepted=ok,trace=trace))
     if ok:
      rv,pro=other,trial
      for i,z in enumerate(paths,first):
       winner[i]=dict(winner[i],clips=z,source="multi_stop_exact_cut_search",reference=None)
      break
   if rv["station_seams_compatible"]:break
 if any(t["accepted"] for t in multi_trials):
  save(a.out/'proposal.json',pro)
  with conn(CANONICAL) as verify_graph:
   updated_rows,_,_=plan(verify_graph,SixStepGraph(verify_graph),[q["clips"] for q in winner],st)
 removed_for_regression=[]
 if not (good_legs(old)<=good_legs(rv) and good_joins(old)<=good_joins(rv)):
  removed_for_regression=[dict(leg=i,**q["reference"]) for i,q in enumerate(winner) if q["reference"]]
  save(a.out/'rejected_donor_chain.json',pro)
  save(a.out/'rejected_donor_chain_verdict.json',rv)
  # Never exchange an already verified interval or station seam for a new one.
  pro=dict(day=x['day'],run=x['run'],legs=[{"clips":z} for z in original])
  save(a.out/'proposal.json',pro)
  rv=old if a.case_file else verify(a.out/'proposal.json')
  winner=[next(q for q in initial if q["source"]=="seed") for initial in original_options]
  with conn(CANONICAL) as verify_graph:
   updated_rows,_,_=plan(verify_graph,SixStepGraph(verify_graph),original,st)
 if a.old_pack_trial:
  rv=dict(rv,old_pack_trial=True,publishable=False)
 save(a.out/'whole_context.json',rv)
 stage(6,"整车联合拼接、原生核验并反查主表",selected=[q['source'] for q in winner],
   unresolved_local_seams=[j["stop_seq"] for j in rv["joins"] if not j["same_port_and_supported"]],updated_rows=updated_rows,whole_pass=rv["strict_track_and_clock_chain"],
   legs_pass=sum(q["strict"] for q in rv["legs"]),legs_total=len(rv["legs"]),
   joins_pass=sum(q["same_port_and_supported"] for q in rv["joins"]),joins_total=len(rv["joins"]),
   verified_fallback_trials=retry,verified_multi_stop_trials=multi_trials,
   initial_native_proof_source=initial_native_proof_source,
   rejected_donors_for_regression=removed_for_regression,
   scheduled_reversals=[{"stop_seq":j["stop_seq"],"station":st[j["stop_seq"]][2]} for j in rv["joins"] if j.get("movement")=="scheduled_same_berth_reversal"],
   selected_references=[dict(leg=i,passed_native=rv["legs"][i]["strict"],**q["reference"]) for i,q in enumerate(winner) if q["reference"]],
   held_intervals=[{"index":q["index"],"reason":q["reason"]} for q in rv["legs"] if not q["strict"]],
   regressed_previously_passed_station_seams=sorted(certified_seams-{q["stop_seq"] for q in rv["joins"] if q["same_port_and_supported"]}),formal_writes=0)
 print(json.dumps({k:v for k,v in log["steps"][-1].items() if k not in ("selected","updated_rows")},ensure_ascii=False),flush=True)
if __name__=="__main__":
 if os.name!="nt" or os.environ.get('RS_SINGLE_CASE_OFFICIAL')!='1':
  main()
 else:
  import ctypes
  from ctypes import wintypes
  k32=ctypes.WinDLL('kernel32',use_last_error=True)
  k32.CreateMutexW.argtypes=(ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR)
  k32.CreateMutexW.restype=wintypes.HANDLE
  k32.WaitForSingleObject.argtypes=(wintypes.HANDLE,wintypes.DWORD)
  k32.WaitForSingleObject.restype=wintypes.DWORD
  k32.ReleaseMutex.argtypes=(wintypes.HANDLE,)
  k32.CloseHandle.argtypes=(wintypes.HANDLE,)
  h=k32.CreateMutexW(None,False,r'Local\RailScopeSixStepSingleTrainV1')
  if not h:raise ctypes.WinError(ctypes.get_last_error())
  try:
   acquired=k32.WaitForSingleObject(h,0xffffffff)
   if acquired not in (0,0x80):raise RuntimeError(f'RailScope serial gate failed: {acquired}')
   try:main()
   finally:k32.ReleaseMutex(h)
  finally:k32.CloseHandle(h)

