"""Pinned reference clips help explain failures before widening the graph."""
import itertools,json,math
from wide_pilot import Graph,conn,DB,SQL
def summarize_junction(g,n,e1,e2):
 a,b=g.edge(e1),g.edge(e2);t,degree=g.junction(n)
 extras=[(e,g.edge(e)[5],g.edge(e)[8]) for e,_ in g.arcs(n) if e not in (e1,e2)]
 angle=g.tangent_dot(e1,e2,n)
 return {"node":g.g.execute("select source_ref from node where id=?",(n,)).fetchone()[0],"tags":t,"incident_count":degree,"join_sources":[a[5],b[5]],"extra_rails":extras,"turn_deg":None if angle is None else round(180-math.degrees(math.acos(min(1,max(-1,angle)))),2)}
def diagnosis(c,g,native_check,limit=3):
 with conn(DB) as d:
  buckets=[]
  for a,b in zip(c["stops"],c["stops"][1:]):
   keep={}
   for raw,who in d.execute(SQL,(a[1],b[1],c["day"])):
    clips=json.loads(raw)
    if clips:
     key=tuple((e,dr,round(x,7),round(y,7)) for e,dr,x,y in clips)
     keep.setdefault(key,(clips,who))
   buckets.append(list(keep.values()))
  sample=[];cand=None
  if all(buckets):
   for joined in itertools.islice(itertools.product(*buckets),limit):
    path={"day":c["day"],"run":c["run"],"legs":[{"clips":clips} for clips,_ in joined]}
    r=native_check(path)
    roles=[]
    for i,(clips,who) in enumerate(joined):
     hold=r["legs"][i]["reason"]
     if hold=="strict_track_role_rejected":
      for e,_,a,b in clips:
       x=g.edge(e)
       if x[8] in ("yard","siding","spur","unknown","freight"):
        roles.append({"leg":i,"source":x[5],"class":x[8],"use":x[9].get("railway:traffic_mode"),"m":round(x[4]*abs(a-b),1)})
    rev=[]
    for i,((a,_),(b,_)) in enumerate(zip(joined,joined[1:]),1):
     a,b=a[-1],b[0]
     if a[0]==b[0] and a[1]!=b[1] and abs(a[3]-b[2])<1e-7:
      st=c["stops"][i];confirmed=any(z.get("stop_seq")==i and z.get("movement")=="scheduled_same_berth_reversal" for z in r["joins"]);rev.append({"seq":i,"station":st[2],"dwell_s":st[4]-st[3],"source":g.edge(a[0])[5],"status":"scheduled_same_berth_reversal" if confirmed else "reverse_movement_evidence_required"})
    links=[summarize_junction(g,z["node"],z["incoming_edge"],z["outgoing_edge"]) for v in r["legs"] for z in v["notes"] if z["reason"]=="missing_junction_label"]
    j={"sources":[x[1] for x in joined],"native":r,"possible_call_reversals":rev,"track_role_witnesses":roles,"missing_switch_witnesses":links}
    sample.append(j)
    if r.get("strict_track_and_clock_chain"):
     cand=(path,r);break
 return {"option_counts":list(map(len,buckets)),"samples":sample,"verified":bool(cand)},cand
