"""Unrestricted line-family junction probe, one dated case; OSM geometry is candidate-only."""
import itertools,json,heapq,math,pathlib,sys,collections
from wide_pilot import Graph,conn,DB,DATA,SCOPE,SQL
from explicit_stop import station_ports
def signed_contacts(db,station,day,arrive):
 roles=("u.station","s.station")[not arrive]
 sql=f"""SELECT l.edges,r.code FROM run r JOIN corridor c ON c.id=r.corridor
 JOIN stop s ON s.run=r.id JOIN stop u ON u.run=r.id AND u.seq=s.seq+1
 JOIN motion m ON m.run=r.id AND m.day=r.day AND m.stationary=0 AND m.start=s.departure AND m.end=u.arrival
 JOIN leg l ON l.id=m.leg AND l.origin=s.station AND l.destination=u.station
 WHERE r.day=?1 AND r.record='dated_plan' AND {roles}=?2
 AND c.verification='automatic_reference' AND instr(c.source,char(27169,25311))=0 AND instr(lower(c.source),'simulation')=0
 AND json_extract(c.parts,'$['||s.seq||']')=l.id AND s.departure<u.arrival
 ORDER BY r.code LIMIT 3000"""
 ans={}
 for raw,code in db.execute(sql,(day,station)):
  clips=json.loads(raw);c=clips[-1 if arrive else 0]
  k=(c[0],bool(c[1]),round(c[3 if arrive else 2],8))
  ans.setdefault(k,code)
 return ans
def project(graph,source,max_alignment_error_m=1.5):
 e,f=source["median_way"],(source["longitude"],source["latitude"])
 out=[];cs=math.cos(math.radians(f[1]))*111195
 for (edge,) in graph.g.execute("SELECT e.id FROM entity e JOIN edge a ON a.id=e.id WHERE e.source_ref=?",("osm:way:"+str(e),)):
  z=graph.shape(edge); best=(1e30,0);dist=0
  for a,b in zip(z,z[1:]):
   x=(a[0]-f[0])*cs;y=(a[1]-f[1])*111195;dx=(b[0]-a[0])*cs;dy=(b[1]-a[1])*111195;len2=dx*dx+dy*dy
   if not len2:continue
   h=max(0,min(1,-(x*dx+y*dy)/len2));gap=math.hypot(x+h*dx,y+h*dy)
   if gap<best[0]:best=(gap,dist+h*math.sqrt(len2))
   dist+=math.sqrt(len2)
  if dist>0 and best[0]<max_alignment_error_m and .00001<best[1]/dist<.99999:
   for direction in (True,False):
    if graph.track(edge,direction):out.append((edge,direction,round(best[1]/dist,8)))
 return out
def terminal_platform_cuts(graph,observations,mainline_raw_ids=None,max_alignment_error_m=1.5):
 """Add independently mapped adjacent faces; never replace or reverse an existing cut."""
 out={}
 for evidence in observations:
  if evidence.get("side") not in (-1,1):continue
  if mainline_raw_ids is not None and evidence.get("median_way") not in mainline_raw_ids:continue
  for cut in project(graph,evidence,max_alignment_error_m=max_alignment_error_m):
   out.setdefault(cut,evidence)
 return out
def price(track,f):return track[2]*f*3.6/track[3]
class Reach:
 def __init__(self,g,bounds,time,back=False,limit=80000):
  self.g=g;self.back=back;self.time=time;self.dist={};self.parents={};self.anchor={};self.visited=set();self.limited=False
  pq=[];counter=itertools.count()
  for (e,d,f),proof in bounds.items():
   q=g.track(e,d)
   if not q:continue
   end=float(not d) if back else float(d)
   c=price(q,abs(f-end));state=(q[0 if back else 1],e)
   if c>=self.dist.get(state,math.inf):continue
   self.dist[state]=c;self.anchor[state]=proof
   self.parents[state]=(None,[e,d,end,f] if back else [e,d,f,end])
   heapq.heappush(pq,(c,next(counter),state))
  while pq:
   c,_,s=heapq.heappop(pq)
   if c!=self.dist[s] or s in self.visited:continue
   if c>time:break
   if len(self.visited)>=limit:self.limited=True;break
   self.visited.add(s);n,prior=s
   for e,orientation in g.arcs(n):
    d=bool(not orientation) if back else bool(orientation)
    q=g.track(e,d)
    if not q or not (g.transfer(e,prior,n) if back else g.transfer(prior,e,n)):continue
    nxt=(q[0 if back else 1],e);score=c+price(q,1)
    if score>time or score>=self.dist.get(nxt,math.inf):continue
    self.dist[nxt]=score;self.parents[nxt]=(s,[e,d,float(not d),float(d)]);self.anchor[nxt]=self.anchor[s]
    heapq.heappush(pq,(score,next(counter),nxt))
 def path(self,cut):
  e,d,f=cut;q=self.g.track(e,d)
  if not q:return None
  n=q[1 if self.back else 0]
  start=float(d) if self.back else float(not d)
  tail=[e,d,f,start] if self.back else [e,d,start,f]
  extra=price(q,abs(f-start))
  opts=sorted((self.dist[(n,other)],(n,other)) for other,_ in self.g.arcs(n) if (n,other) in self.visited and (self.g.transfer(e,other,n) if self.back else self.g.transfer(other,e,n)))
  for t,s in opts:
   if t+extra>self.time:break
   proof=self.anchor[s];parts=[tail]
   while s is not None:
    s,z=self.parents[s];parts.append(z)
   if not self.back:parts.reverse()
   parts=[z for z in parts if abs(z[2]-z[3])>1e-9]
   if parts and self.g.metrics(parts,self.time):return parts,proof
  return None
def lines(g,parts):
 out=[]
 for e in parts:
  names=sorted({n for n, in g.execute("select j.name from line_member m join entity j on j.id=m.line_id where m.member_id=? and j.kind='line'",(e[0],))})
  if names and (not out or names!=out[-1]):out.append(names)
 return out
def run(b,external,graph_type=Graph,diagnostic=False):
 s=b["stops"];assert len(s)==3
 with conn(DB) as d,conn(DATA/"packs"/SCOPE/"canonical.sqlite") as g:
  graph=graph_type(g);times=[z[3]-a[4] for a,z in zip(s,s[1:])]
  l=signed_contacts(d,s[0][1],b["day"],False);r=signed_contacts(d,s[2][1],b["day"],True)
  def direct(o,z,idx):
   out={}
   for raw,code in d.execute(SQL,(o,z,b["day"])):
    c=json.loads(raw)[idx];out.setdefault((c[0],c[1],round(c[2 if idx==0 else 3],8)),code)
   return out
  old_l=direct(s[0][1],s[1][1],0);old_r=direct(s[1][1],s[2][1],-1)
  mids={k:{"type":"signed_dated_stop","reference":v} for k,v in (signed_contacts(d,s[1][1],b["day"],False)|signed_contacts(d,s[1][1],b["day"],True)).items() if 1e-7<k[2]<1-1e-7}
  for f in external["details"]:
   for k in project(graph,f):
    mids.setdefault(k,{"type":"osm_platform_geometry_candidate","platform":f["platform"],"adjacent_track":f["median_way"],"mean_gap_m":round(f["mean_gap"],2)})
  trials=[]; solutions=[]
  def catchments(front):
   counts=collections.Counter()
   query="SELECT DISTINCT j.name FROM line_member m JOIN entity j ON j.id=m.line_id WHERE m.member_id=? AND j.kind='line' AND j.class='railway'"
   for e in {v[1] for v in front.visited}:
    counts.update(n for n, in g.execute(query,(e,)))
   return dict(counts.most_common())
  tiers=(("adjacent_signed",old_l,old_r,times),("wider_all_dated_passenger_ports",l,r,times),("diagnostic_time_budget_only",l,r,[max(2700,t) for t in times]))
  if diagnostic:tiers=tiers[1:2]
  for tier,L,R,ts in tiers:
   a=Reach(graph,L,ts[0]);z=Reach(graph,R,ts[1],True)
   trial={"tier":tier,"outer_cut_counts":[len(L),len(R)],"states":[len(a.visited),len(z.visited)],"railway_line_reach":[catchments(a),catchments(z)],"budget_limited":[a.limited,z.limited],"stops":[]}
   trials.append(trial)
   for cut,w in mids.items():
    h=a.path(cut);j=z.path(cut);trial["stops"].append({"cut":cut,"evidence":w,"arrival":bool(h),"departure":bool(j)})
    if not (h and j):continue
    if not graph.metrics([h[0][-1],j[0][0]],86400):continue
    scheduled=bool(graph.metrics(h[0],times[0]) and graph.metrics(j[0],times[1]))
    solutions.append({"tier":tier,"scheduled":scheduled,"legs":[{"clips":h[0]},{"clips":j[0]}],"proofs":[h[1],w,j[1]],"lines":[lines(g,h[0]),lines(g,j[0])]})
 selected=next((sol for sol in solutions if sol["scheduled"]),None)
 diag=[{k:v for k,v in sol.items() if k!="legs"} for sol in solutions]
 result={"state":"joint_candidate_for_native_verification" if selected else "no_joint_path_in_tested_scope","run":b["run"],"day":b["day"],"trials":trials,"solution_summary":diag}
 if selected:result.update(selected)
 return result
if __name__=="__main__":
 b,x=(json.loads(pathlib.Path(p).read_bytes()) for p in sys.argv[1:3]);v=run(b,x)
 out=pathlib.Path(sys.argv[3]);out.open("x",encoding="utf-8").write(json.dumps(v,ensure_ascii=False,separators=(",",":")))
 print(json.dumps({k:x for k,x in v.items() if k not in ("legs","trials")}|{"trials":[{k:x for k,x in q.items() if k!="stops"}|{"tested":len(q["stops"]),"arrivals":sum(z["arrival"] for z in q["stops"]),"departures":sum(z["departure"] for z in q["stops"])} for q in v["trials"]]},ensure_ascii=False))
