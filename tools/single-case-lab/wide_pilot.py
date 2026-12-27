"""Single unresolved window pilot. Only signed stop contacts supply inferred boundary cuts."""
import collections, functools, heapq, itertools, json, math, pathlib, sqlite3, struct, sys
from single_case import DATA,DB,SCOPE
SQL="""SELECT DISTINCT l.edges,r.code FROM run r JOIN corridor c ON c.id=r.corridor
 JOIN stop s ON s.run=r.id AND s.station=?1 JOIN stop u ON u.run=r.id AND u.seq=s.seq+1 AND u.station=?2
 JOIN motion m ON m.run=r.id AND m.day=r.day AND m.stationary=0 AND m.start=s.departure AND m.end=u.arrival
 JOIN leg l ON l.id=m.leg AND l.origin=s.station AND l.destination=u.station
 WHERE r.day=?3 AND r.record='dated_plan' AND c.verification='automatic_reference'
 AND instr(c.source,char(27169,25311))=0 AND instr(lower(c.source),'simulation')=0
 AND json_extract(c.parts,'$['||s.seq||']')=l.id AND s.departure<u.arrival ORDER BY r.code LIMIT 32"""
def conn(p): return sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
class Graph:
 def __init__(self,g):self.g=g;self.search_reports=[]
 @functools.lru_cache(None)
 def edge(self,e):
  row=self.g.execute("""SELECT t.from_node,t.to_node,t.forward,t.reverse,t.meters,j.source_ref,j.status,j.kind,j.class,s.tags
    FROM edge t JOIN entity j ON j.id=t.id JOIN source_object s ON s.ref=j.source_ref WHERE t.id=?""",(e,)).fetchone()
  return (*row[:-1],json.loads(row[-1])) if row else None
 @functools.lru_cache(None)
 def arcs(self,n):
  return self.g.execute("SELECT id,1 FROM edge WHERE from_node=? UNION ALL SELECT id,0 FROM edge WHERE to_node=?",(n,n)).fetchall()
 @functools.lru_cache(None)
 def junction(self,n):
  hit=self.g.execute("SELECT s.tags FROM node n JOIN source_object s ON n.source_ref=s.ref WHERE n.id=?",(n,)).fetchone()
  t=json.loads(hit[0]) if hit else {}
  return t,sum(self.edge(e)[6:8]==("operating","rail") for e,_ in self.arcs(n))
 @functools.lru_cache(None)
 def shape(self,e):
  row=self.g.execute("SELECT wgs84_wkb FROM geometry WHERE entity_id=?",(e,)).fetchone()
  if not row or row[0] is None:return ()
  buf=row[0]; end="<" if buf[0]==1 else ">"
  kind,n=struct.unpack_from(end+"II",buf,1)
  if kind!=2 or n<2 or len(buf)!=9+16*n:return ()
  return tuple(struct.iter_unpack(end+"dd",buf[9:]))
 def diamond_straight(self,a,b,n):
  x,y=self.edge(a),self.edge(b)
  row=self.g.execute("SELECT source_ref,longitude,latitude FROM node WHERE id=?",(n,)).fetchone()
  if not row or not row[0].startswith("osm:node:") or x[5]!=y[5] or not x[5].startswith("osm:way:"):return False
  if (x[1]==n)!=(y[0]==n):return False
  if (x[0] if x[1]==n else x[1])==(y[1] if y[0]==n else y[0]):return False
  def ray(e,z):
   pts=self.shape(e)
   if not pts:return None
   if z[0]!=n:pts=pts[::-1]
   k=math.cos(math.radians(row[2]))*111195
   if math.hypot((pts[0][0]-row[1])*k,(pts[0][1]-row[2])*111195)>0.25:return None
   for pt in pts[1:]:
    dx=(pt[0]-pts[0][0])*k;dy=(pt[1]-pts[0][1])*111195;norm=math.hypot(dx,dy)
    if norm>=.25:return dx/norm,dy/norm
  u,v=ray(a,x),ray(b,y)
  return bool(u and v and u[0]*v[0]+u[1]*v[1]<=-0.984807753012208)
 @functools.lru_cache(None)
 def tangent_25(self,e,n):
  z=self.edge(e)
  pts=self.shape(e)
  if z[0]!=n:pts=pts[::-1]
  if len(pts)<2:return None
  ox,oy=pts[0];k=math.cos(math.radians(oy));dist=0.;v=None
  for a,b in zip(pts,pts[1:]):
   dx=(b[0]-a[0])*k;dy=b[1]-a[1];length=math.hypot(dx,dy)*111195
   if length<=0:continue
   f=min(1.,(25.-dist)/length);v=((a[0]-ox)*k+dx*f,a[1]-oy+dy*f);dist+=length
   if dist>=25.:break
  if v:
   length=math.hypot(*v)
   if length>0:return v[0]/length,v[1]/length
 def tangent_dot(self,a,b,n):
  x,y=self.tangent_25(a,n),self.tangent_25(b,n)
  return None if x is None or y is None else x[0]*y[0]+x[1]*y[1]
 def transfer(self,a,b,n):
  t,degree=self.junction(n)
  if a==b:return False
  dot=self.tangent_dot(a,b,n)
  if dot is None or dot>0.5:return False
  if t.get("railway") in ("railway_crossing","crossing","diamond_crossing","level_crossing") or t.get("crossing")=="diamond":
   return self.diamond_straight(a,b,n)
  if degree<=2 or t.get("railway")=="switch" or self.edge(a)[5]==self.edge(b)[5]:return True
  if dot>-.9986295347545738:return False
  if not all(self.edge(e)[6:8]==("operating","rail") and self.edge(e)[8] in ("high_speed","conventional") and self.edge(e)[9].get("usage")=="main" and self.edge(e)[9].get("railway:traffic_mode")=="passenger" and not self.edge(e)[9].get("service") for e in (a,b)):return False
  rem=[self.edge(e) for e,_ in self.arcs(n) if e not in (a,b) and self.edge(e)[6:8]==("operating","rail")]
  if not all(z[8]=="yard" and z[9].get("service")=="yard" for z in rem):return False
  ref=self.edge(a)[9].get("ref")
  if not ref or ref!=self.edge(b)[9].get("ref"):return False
  return bool(self.g.execute("SELECT EXISTS(SELECT 1 FROM line_member a JOIN line_member b ON a.line_id=b.line_id JOIN entity j ON j.id=a.line_id WHERE a.member_id=? AND b.member_id=? AND j.kind='line' AND j.class='railway' AND j.status IN ('operating','unknown'))",(a,b)).fetchone()[0])
 def track(self,e,d,retained=False):
  z=self.edge(e)
  if not z or not z[2 if d else 3] or z[6:8]!=("operating","rail") or z[8] in ("yard","industrial") or z[9].get("usage") in ("industrial","military") or (z[9].get("service") in ("spur","yard")):
   return None
  tag=z[9].get("maxspeed:forward" if d else "maxspeed:backward",z[9].get("maxspeed",""))
  speed=float(tag) if isinstance(tag,str) and tag.isdecimal() and float(tag)>0 else (45 if z[8]=="siding" or z[9].get("service")=="siding" else 250 if z[8]=="high_speed" else 120)
  return (z[0],z[1],z[4],min(speed,350)) if d else (z[1],z[0],z[4],min(speed,350))
 def metrics(self,clips,secs,retained=False):
  distance=lower=0; prev=None
  for e,d,a,b in clips:
   x=self.track(e,d,retained)
   if not x or not (0<=a<=1 and 0<=b<=1 and (b>a if d else b<a)):return None
   u,v,l,s=x
   if prev:
    pe,pd,pb,pv=prev
    if pe==e:
     if pd!=d or abs(pb-a)>1e-7:return None
    elif pv!=u or abs(pb-int(bool(pd)))>1e-7 or abs(a-int(not d))>1e-7 or not self.transfer(pe,e,u):return None
   distance+=l*abs(b-a);lower+=l*abs(b-a)*3.6/s;prev=(e,d,b,v)
  return {"meters":distance,"time_lower_s":lower,"scheduled_s":secs} if 0<lower<=secs else None
 def search(self,left,right,secs,allowed,max_states,prefer_continuity=False):
  if prefer_continuity:
   best=self._search(left,right,secs,allowed,max_states,True)
   if best:return best
  return self._search(left,right,secs,allowed,max_states,False)
 def _search(self,left,right,secs,allowed,max_states,prefer):
  se,sd,_,sf=left;te,td,tf,_=right
  start=self.track(se,sd);goal=self.track(te,td)
  stats=collections.Counter();blocked={};count=0
  def waypoint(n):
   if not n:return None
   q=self.g.execute("select source_ref,longitude,latitude from node where id=?",(n,)).fetchone()
   return dict(canonical_node=n,osm=q[0],lon=q[1],lat=q[2]) if q else dict(canonical_node=n)
  def identity(e,d,f):
   z=self.edge(e)
   return dict(edge=e,direction="forward" if d else "reverse",fraction=f,
    osm=z[5],name=z[9].get("name"),ref=z[9].get("ref"),role=z[8],flags=list(z[2:4])) if z else dict(edge=e,direction=d,fraction=f)
  def record(reason,n=None,a=None,e=None,d=None):
   stats[reason]+=1
   samples=blocked.setdefault(reason,[])
   if len(samples)<3 and (n,a,e,d) not in samples:samples.append((n,a,e,d))
  def done(status,route=None):
   self.search_reports.append(dict(status=status,mode="continuity_preferred" if prefer else "physical_time",
    time_budget_s=secs,state_budget=max_states,expanded_states=count,allowed_edge_count=None if allowed is None else len(allowed),
    left=identity(se,sd,sf),right=identity(te,td,tf),
    rejection_counts=dict(stats),examples={reason:[dict(node=waypoint(n),incoming=self.edge(a)[5] if a and self.edge(a) else None,
       outgoing=self.edge(e)[5] if e and self.edge(e) else None,direction=d) for n,a,e,d in vals] for reason,vals in blocked.items()}))
   return route
  if not start or not goal:return done("invalid_left_port" if not start else "invalid_right_port")
  if se==te:
   clip=[[se,sd,sf,tf]]
   return done("found",clip) if sd==td and self.metrics(clip,secs) else done("same_track_cut_conflict")
  first=[se,sd,sf,float(bool(sd))];last=[te,td,float(not td),tf]
  price=lambda x,frac:x[2]*frac*3.6/x[3]
  serial=itertools.count(); state=(start[1],se); weight=price(start,abs(first[3]-sf))
  # Soft ranking only. Scheduled time is checked on actual track time, not rank cost.
  def bias(a,b):
   if not prefer:return 0.
   z=[self.edge(e)[9] for e in (a,b)]
   return 20. if any(t.get("service")=="crossover" for t in z) and not all(t.get("service")=="crossover" for t in z) else 0.
  queue=[(weight,next(serial),state)];dist={state:weight};elapsed={state:weight};parents={};count=0
  while queue and count<max_states:
   cost,_,cur=heapq.heappop(queue)
   if cost!=dist[cur]:continue
   actual=elapsed[cur]
   count+=1;n,prior=cur
   if n==goal[0] and self.transfer(prior,te,n) and actual+price(goal,abs(tf-last[2]))<=secs:
    mid=[]
    while cur in parents:
     cur,part=parents[cur];mid.append(part)
    return done("found",[first,*reversed(mid),last])
   for e,d in self.arcs(n):
    if e in (se,te):continue
    if allowed is not None and e not in allowed:record("outside_line_filter",n,prior,e,d);continue
    z=self.track(e,d)
    if not z:
     ee=self.edge(e)
     r="direction_not_permitted" if ee and not ee[2 if d else 3] else "track_role_or_inactive"
     record(r,n,prior,e,d);continue
    if not self.transfer(prior,e,n):
     tags,degree=self.junction(n);dot=self.tangent_dot(prior,e,n)
     r=("same_track_reversal" if prior==e else "flat_crossing" if tags.get("railway") in ("railway_crossing","crossing","diamond_crossing","level_crossing") or tags.get("crossing")=="diamond" else
        "geometry_unverified" if dot is None else "sharp_turn_or_reversal" if dot>.5 else
        "branch_connection_unverified" if degree>=3 and tags.get("railway")!="switch" else "other_join")
     record(r,n,prior,e,d);continue
    nxt=(z[1],e);running=actual+price(z,1);v=cost+price(z,1)+bias(prior,e)
    if running>secs:record("time_budget",n,prior,e,d);continue
    if v<dist.get(nxt,math.inf):
     dist[nxt]=v;elapsed[nxt]=running;parents[nxt]=(cur,[e,bool(d),float(not d),float(bool(d))]);heapq.heappush(queue,(v,next(serial),nxt))
  return done("state_budget_hit" if queue and count>=max_states else "frontier_exhausted")
def solve(b):
 case=b["native"]["result"];st=b["stops"]; day=b["day"]
 gaps=[i for i,w in enumerate(case["windows"]) if w["status"]!="local_candidate"]
 if len(gaps)!=1:return {"state":"different_problem","gaps":gaps}
 k=gaps[0]
 if not 0<k<len(st)-2:return {"state":"outer_boundary_missing","gap":k}
 with conn(DB) as d,conn(DATA/"packs"/SCOPE/"canonical.sqlite") as g:
  graph=Graph(g); legs=[]; attempts=[]
  times=[s[3]-a[4] for a,s in zip(st,st[1:])]
  def refs(i, contacts_only=False):
   aa,bb=st[i][1],st[i+1][1]; out=[]
   present=set()
   for raw,code in d.execute(SQL,(aa,bb,day)):
    clips=json.loads(raw); key=tuple((x[0],bool(x[1]),round(x[2],7),round(x[3],7)) for x in clips)
    if key not in present and (graph.metrics(clips,times[i],retained=True) or (contacts_only and graph.track(clips[-1 if i<k else 0][0],clips[-1 if i<k else 0][1]))):present.add(key);out.append((clips,code))
   return out
  for i in range(len(st)-1):legs.append([] if i==k else refs(i))
  sources=[]; found_gap=None
  for L,lc in refs(k-1,True):
   for R,rc in refs(k+1,True):
    left,right=L[-1],R[0]
    ids=lambda e:{r[0] for r in g.execute("select line_id from line_member where member_id=?",(e,))}
    common=ids(left[0])&ids(right[0]);sources.append([lc,rc,left,right,sorted(common)])
    for tier in range(2):
     if not common and tier==0:continue
     subset={e for line in common for (e,) in g.execute("select member_id from line_member where line_id=?",(line,))} if tier==0 else None
     route=graph.search(left,right,times[k],subset,(12000,25000)[tier])
     score=graph.metrics(route,times[k]) if route else None
     attempts.append({"tier":"shared_line_seed" if tier==0 else "all_active_rail","matched":bool(score),"left_source":lc,"right_source":rc})
     if score:
      found_gap={"state":"gap_graph_witness_pending_native_validation","run":b["run"],"gap":k,"signed_window_boundaries":sources[-1],"outer_window":[st[k-1][2],st[k+2][2]],"gap_stops":[st[k][2],st[k+1][2]],"gap_metrics":score,"num_gap_clips":len(route),"gap_clips":route,"native_whole_pass":False,"actual_dispatch_verified":False,"formal_writes":0}
      trial=[*legs];trial[k]=[(route,"physical_search_from_signed_stop_contacts")]
      seq=[([],[])]
      for options in trial:
       nxt=[]
       for clips,prov in options:
        for full,history in seq:
         if not full or graph.metrics([full[-1],clips[0]],24*3600,retained=True):
          nxt.append((full+clips,history+[(clips,prov)]))
       seq=nxt[:32]
      if seq:
       line_names=[r[0] for i in sorted(common) for r in g.execute("select name from entity where id=?",(i,))]
       return {"state":"whole_graph_witness_pending_native_validation","run":b["run"],"gap":k,"signed_window_boundaries":sources[-1],"outer_window":[st[k-1][2],st[k+2][2]],"gap_stops":[st[k][2],st[k+1][2]],"named_line_hypotheses":line_names,"gap_metrics":score,"num_gap_clips":len(route),"attempts":attempts,"legs":[{"clips":c,"provenance":s,"metrics":graph.metrics(c,t,retained=(s!="physical_search_from_signed_stop_contacts"))} for (c,s),t in zip(seq[0][1],times)],"formal_writes":0,"native_whole_pass":False,"actual_dispatch_verified":False}
  if found_gap:
   return dict(found_gap,attempts=attempts,number_of_signed_options_by_leg=list(map(len,legs)))
  return {"state":"not_resolved","run":b["run"],"sources":sources,"attempts":attempts,"number_of_signed_options_by_leg":list(map(len,legs))}
if __name__=="__main__":
 p=pathlib.Path(sys.argv[1]); v=solve(json.loads(p.read_bytes()))
 out=p.with_name("wide-pilot-v3-"+p.name)
 with out.open("x",encoding="utf8") as f:json.dump(v,f,ensure_ascii=False,indent=2)
 print(json.dumps({k:x for k,x in v.items() if k not in ("legs","gap_clips")},ensure_ascii=False))
