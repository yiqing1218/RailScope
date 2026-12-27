"""Splice only independently read signed overlaps on the same oriented physical edge."""
import collections, itertools, json
from corridor_plan import fuse
from wide_pilot import DATA,DB,SCOPE,Graph,SQL,conn
def overlap_pairs(a,b):
  bb=collections.defaultdict(list)
  for j,x in enumerate(b):bb[(x[0],x[1])].append((j,x))
  for i,c in enumerate(a):
   for j,x in bb[(c[0],c[1])]:
    lo=max(min(c[2:]),min(x[2:]));hi=min(max(c[2:]),max(x[2:]))
    if hi-lo>1e-7:yield i,j,(lo+hi)/2
def exact_seam(a,b):
 x,y=a[-1],b[0]
 return x[0]==y[0] and x[1]==y[1] and abs(x[3]-y[2])<=1e-7
def donor_leg(d,day,spec):
 row=d.execute("""SELECT l.edges FROM run r JOIN corridor c ON c.id=r.corridor
  JOIN json_each(c.parts) j JOIN leg l ON l.id=j.value
  WHERE r.code=?1 AND r.day=?2 AND r.record='dated_plan' AND l.origin=?3 AND l.destination=?4
  AND c.verification='automatic_reference' AND instr(lower(c.source),'simulation')=0
  AND instr(c.source,char(27169,25311))=0 AND (EXISTS(SELECT 1 FROM motion m WHERE m.run=r.id AND m.day=r.day AND m.leg=l.id AND m.stationary=0)
 OR EXISTS(SELECT 1 FROM train_motion_reuse p JOIN run q ON q.id=p.source_run AND q.day=p.source_day
 JOIN motion m ON m.run=q.id AND m.day=q.day AND m.leg=l.id AND m.stationary=0
 WHERE p.target_run=r.id AND p.target_day=r.day AND q.record='dated_plan' AND q.corridor=r.corridor
 AND q.code=r.code AND q.departure=r.departure AND q.arrival=r.arrival
 AND length(p.proof_sha256)=64 AND lower(p.proof_sha256) NOT GLOB '*[^0-9a-f]*'
 AND NOT EXISTS(SELECT seq,station,arrival,departure FROM stop WHERE run=r.id EXCEPT SELECT seq,station,arrival,departure FROM stop WHERE run=q.id)
 AND NOT EXISTS(SELECT seq,station,arrival,departure FROM stop WHERE run=q.id EXCEPT SELECT seq,station,arrival,departure FROM stop WHERE run=r.id)))
  ORDER BY r.id LIMIT 1""",(spec["code"],day,spec["origin"],spec["destination"])).fetchone()
 if not row:raise ValueError("missing exact dated signed donor leg")
 return json.loads(row[0])
def run(case,spec):
 day=case["day"];st=case["stops"];k=spec["splice_leg"]
 if not 0<=k<len(st)-1:raise ValueError("invalid splice leg")
 if spec["before"]["origin"]!=st[k][1] or spec["after"]["destination"]!=st[k+1][1]:raise ValueError("signed geometry has wrong booked endpoints")
 with conn(DATA/"research"/"research.sqlite") as d,conn(DB) as fixture,conn(DATA/"packs"/SCOPE/"canonical.sqlite") as g:
  graph=Graph(g);a=donor_leg(d,day,spec["before"]);b=donor_leg(d,day,spec["after"])
  ix=list(overlap_pairs(a,b));options=[]
  for i,j,portion in ix:
   x,y=a[i],b[j]
   p=fuse(a[:i]+[[x[0],x[1],x[2],portion],[y[0],y[1],portion,y[3]]]+b[j+1:])
   dist=sum(graph.edge(e)[4]*abs(x-y) for e,dr,x,y in p)
   options.append((dist,i,j,x[0],portion,p))
  if not options:return {"state":"signed_sources_have_no_same_direction_overlap"}
  min_m=min(x[0] for x in options)
  dist,i,j,join,pct,leg=min((z for z in options if abs(z[0]-min_m)<=0.05),key=lambda x:(x[1],x[2]))
  rows=[[]]
  for idx,(x,y) in enumerate(zip(st,st[1:])):
   if idx==k:opts=[(spec["before"]["code"]+"+"+spec["after"]["code"],leg)]
   else:
    rr={}
    for raw,code in fixture.execute(SQL,(x[1],y[1],day)):
     c=json.loads(raw)
     if c:rr.setdefault(tuple((e,d,round(a,7),round(b,7)) for e,d,a,b in c),(code,c))
    opts=rr.values()
   rows=list(itertools.islice((p+[q] for p in rows for q in opts if not p or exact_seam(p[-1][1],q[1])),64))
   if not rows:break
  meta={"same_directed_overlaps":len(ix),"splice_edge":join,"splice_fraction":pct,"splice_km":round(dist/1000,3),"splice_budget_s":st[k+1][3]-st[k][4],"references":[spec["before"],spec["after"]]}
  if not rows:return meta|{"state":"overlap_found_but_station_chain_unresolved"}
  return meta|{"state":"signed_splice_candidate_for_native_verify","run":case["run"],"day":day,"leg_provenance":[code for code,c in rows[0]],"legs":[{"clips":c} for code,c in rows[0]]}
