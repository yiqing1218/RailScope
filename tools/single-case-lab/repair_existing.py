"""Verify existing directed clips first; generate alternatives only at failed locations."""
import json,time
from corridor_plan import fuse
from signed_overlap import donor_leg
from through_donor import through
from wide_pilot import Graph, SQL, conn, DB, DATA, SCOPE
from wide_joint_frontier import signed_contacts
from joint_platform_repair import pair_candidates,ProvisionalBranchGraph

def weak(verdict):
 return ({l["index"] for l in verdict["legs"] if not l["strict"]},
         {j["stop_seq"] for j in verdict["joins"] if not j["same_port_and_supported"]})

def targets(verdict,n):
 bad,seams=weak(verdict)
 # A missing/malformed leg is dealt with before trying to modify a passing neighbour.
 return sorted(bad)+sorted({i for k in seams if not ({k-1,k}&bad) for i in (k-1,k) if 0<=i<n}-bad)

def improvement(old,new):
 ob,os=weak(old); nb,ns=weak(new)
 return nb<=ob and ns<=os and (nb!=ob or ns!=os)

def endpoint_pins(contacts,old=None,arrival=False,limit=3):
 """Use dated stop evidence, not a nearby station or just an edge's name."""
 out=[]
 for e,d,f in contacts:
  exact=old is not None and old[0]==e and old[1]==d and abs(old[3 if arrival else 2]-f)<1e-7
  if exact:f=old[3 if arrival else 2]
  if 0<=f<=1:out.append((not exact,e,d,f))
 return [[e,d,f,f] for _,e,d,f in sorted(set(out))[:limit]]

def repair(case,options,verify,existing=None):
 start=time.monotonic(); trace={"candidate_trials":0,"searches":[],"repaired":[],"track_search_detail":[],"evaluated_alternatives":[]};day=case["day"]; st=case["stops"]
 specs=options.get("signed_through_by_leg",{})
 with conn(DB) as plan,conn(DATA/"research"/"research.sqlite") as db:
  contacts_cache={}
  search_cache=set()
  def anchors(station,arrival,prior):
   key=(station,arrival)
   if key not in contacts_cache:
    contacts_cache[key]=signed_contacts(plan,station,day,arrival)|signed_contacts(db,station,day,arrival)
   return endpoint_pins(contacts_cache[key],prior,arrival)
  def history(i):
   a,b=st[i][1],st[i+1][1]
   return db.execute("select id,edges from leg where origin=? and destination=? and edges is not null order by id limit 8",(a,b)).fetchall()
  def refs(i):
   a,b=st[i][1],st[i+1][1]
   for raw,who in plan.execute(SQL,(a,b,day)).fetchmany(8):
    yield "signed:"+str(who),json.loads(raw)
  def seed(i):
   return next(refs(i),None) or next(((f"stored:{k}",json.loads(raw)) for k,raw in history(i) if raw),("missing",[]))
  def signed_routes(i):
   a,b=st[i][1],st[i+1][1]
   for z in specs.get(str(i),[]):
    seq=[a,*z.get("via",[]),b]
    if len(seq)>7 or len(set(seq))!=len(seq):raise ValueError("invalid intermediate stations")
    try: parts=[donor_leg(db,day,dict(code=z["code"],origin=x,destination=y)) for x,y in zip(seq,seq[1:])]
    except ValueError:continue
    route=through(parts)
    if route:yield "signed_through:"+z["code"],route
  # The target train's own dated geometry takes priority over other trains.
  # Read ordered parts only if their endpoint sequence matches the booked calls.
  def own_dated_route():
   rows=db.execute("""SELECT l.origin,l.destination,l.edges
    FROM run r JOIN corridor c ON c.id=r.corridor
    JOIN json_each(c.parts) j JOIN leg l ON l.id=j.value
    WHERE r.id=? AND r.day=? AND r.record='dated_plan'
    ORDER BY CAST(j.key AS INTEGER)""",(case["run"],day)).fetchall()
   if [(x[0],x[1]) for x in rows]!=[(a[1],b[1]) for a,b in zip(st,st[1:])]:return None
   return [("own_dated_route",json.loads(x[2]) if x[2] else []) for x in rows]
  n=len(st)-1
  if existing:
   if (existing["day"],existing["run"])!=(day,case["run"]) or len(existing["legs"])!=n:raise ValueError("existing route identity/size mismatch")
   seeded=[("supplied",z["clips"]) for z in existing["legs"]]
  else:seeded=own_dated_route() or [seed(i) for i in range(n)]
  original=[clips for _,clips in seeded]
  def pack(l):return {"day":day,"run":case["run"],"legs":[{"clips":x} for x in l]}
  a=time.monotonic(); initial=verify(pack(original))
  trace.update(seed_s=round(a-start,3),initial_verify_s=round(time.monotonic()-a,3),
               initial_bad=sorted(weak(initial)[0]),initial_bad_seams=sorted(weak(initial)[1]),
               seed_sources=[x[0] for x in seeded])
  current=original.copy(); verdict=initial
  for _ in range(n+1):
   if not targets(verdict,n):break
   progress=False
   for i in targets(verdict,n):
    # Recompute before each proposal: fixing a neighbouring seam can remove a target.
    if i not in targets(verdict,n):continue
    seen={json.dumps(current[i],separators=(",",":"))}
    def alternatives():
     def track_alternatives():
      at,dt=st[i+1][3],st[i][4]
      if at is None or dt is None or not 0<at-dt<259200:return
      prior=current[i]
      left=[current[i-1][-1]] if i>0 and current[i-1] else anchors(st[i][1],False,prior[0] if prior else None)
      right=[current[i+1][0]] if i+1<n and current[i+1] else anchors(st[i+1][1],True,prior[-1] if prior else None)
      if not left or not right:return
      with conn(DATA/"packs"/SCOPE/"canonical.sqlite") as g:
       graph=Graph(g)
       for l in left:
        for r in right:
         k=(i,tuple(l),tuple(r),at-dt)
         if k in search_cache:continue
         search_cache.add(k);trace["searches"].append(i)
         marker=len(graph.search_reports)
         route=graph.search(l,r,at-dt,None,25000,prefer_continuity=True)
         trace["track_search_detail"].append({"leg":i,"reports":graph.search_reports[marker:]})
         if route:
          route=[x for x in route if abs(x[3]-x[2])>1e-9]
          if route:yield "signed_boundary_continuity_search",route
     # Repair a physically rejected path under existing certified station boundaries
     # before trying another possibly stale archived alignment.
     reason=next((x.get("reason") for x in verdict["legs"] if x["index"]==i),None)
     early=reason in {"canonical_contact_rejected","junction_connection_unverified","known_flat_crossing_turn","strict_track_role_rejected"}
     if early:yield from track_alternatives()
     yield from signed_routes(i)
     yield from refs(i)
     yield from ((f"stored:{k}",json.loads(raw)) for k,raw in history(i))
     if not early:yield from track_alternatives()
    for source,route in alternatives():
     sig=json.dumps(route,separators=(",",":"))
     if not route or sig in seen:continue
     seen.add(sig); trial=current.copy();trial[i]=route; trace["candidate_trials"]+=1
     new=verify(pack(trial))
     c=new["legs"][i]
     trace["evaluated_alternatives"].append({"leg":i,"source":source,"clips":len(route),"first":route[0],"last":route[-1],
       "meters":c.get("meters"),"time_lower_s":c.get("time_lower_s"),"schedule_s":c.get("scheduled_seconds"),
       "strict":c.get("strict"),"reason":c.get("reason"),"notes":c.get("notes",[]),
       "bad_legs":sorted(weak(new)[0]),"bad_seams":sorted(weak(new)[1])})
     if improvement(verdict,new):
      current,verdict=trial,new;progress=True;trace["repaired"].append({"leg":i,"source":source})
      break
   if not progress:break
  # A valid adjacent leg is not a separate station-port mandate. If a failed
  # segment cannot join its inherited platform, reopen the shared station and
  # verify both intervals together. Never replace an already-valid whole route.
  before_joint=weak(verdict)
  if before_joint[0] or before_joint[1]:
   windows=sorted({j for i in before_joint[0] for j in (i-1,i) if 0<=j<n-1}
                  | {q-1 for q in before_joint[1] if 1<=q<n})
   trace["joint_windows"]=[]
   for k in windows:
    bad,seams=weak(verdict)
    if not ({k,k+1}&bad or k+1 in seams):continue
    jtrace={"legs":[k,k+1],"windows":0,"pairs":0,"native_trials":0}
    trace["joint_windows"].append(jtrace)
    with conn(DATA/"packs"/SCOPE/"canonical.sqlite") as dbgraph:
     for soft,kind in ((False,Graph),(True,ProvisionalBranchGraph)):
      mode={"windows":0,"pairs":0}
      jtrace["provisional_raw_y" if soft else "strict_graph"]=mode
      graph=kind(dbgraph); accepted=False
      for p,q,evidence in pair_candidates(plan,db,graph,st,day,k,current,mode):
       trial=current.copy();trial[k:k+2]=[p,q]
       if trial==current:continue
       jtrace["native_trials"]+=1;trace["candidate_trials"]+=1
       new=verify(pack(trial))
       if improvement(verdict,new):
        current,verdict=trial,new
        trace["repaired"].append({"legs":[k,k+1],"source":"joint_passenger_platform","evidence":evidence})
        accepted=True;break
       nlegs=[v for v in new["legs"] if v["index"] in (k,k+1)]
       review={"evidence":evidence,"bounds_seconds":[[v.get("time_lower_s"),v["scheduled_seconds"]] for v in nlegs],
               "native_reasons":[v.get("reason") for v in nlegs],
               "unverified_joins":[q["node"] for v in nlegs for q in v.get("notes",[]) if q.get("disposition")=="connection_evidence_required"]}
       if not mode.get("best_unverified") or len(mode["best_unverified"]["unverified_joins"])>len(review["unverified_joins"]):
        mode["best_unverified"]=review
       if jtrace["native_trials"]>=4:break
      mode["graph_searches"]=graph.search_reports
      if accepted or jtrace["native_trials"]>=4 or mode.get("ports",0)==0:break
  trace.update(preserved=[i for i in range(n) if current[i]==original[i] and i not in weak(initial)[0]],final_bad=sorted(weak(verdict)[0]),final_bad_seams=sorted(weak(verdict)[1]),elapsed_s=round(time.monotonic()-start,3))
  return pack(current),verdict,trace
