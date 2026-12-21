"""Join dated donor clips across a skipped call; native validation is mandatory."""
import json, time
from corridor_plan import fuse
from signed_overlap import donor_leg,exact_seam
from wide_pilot import DATA,conn

def through(parts):
 if not parts or any(not x for x in parts):return None
 if any(not exact_seam(a,b) for a,b in zip(parts,parts[1:])):return None
 return fuse([clip for p in parts for clip in p])

def probe(case,spec,verify):
 start=time.monotonic(); trace=[]; st=case["stops"]; donor=spec["code"]
 via={int(k):v for k,v in spec["intermediate_by_leg"].items()}
 if any(not 0<=i<len(st)-1 or len(v)>3 or not v for i,v in via.items()):raise ValueError("invalid extra donor calls")
 def don(d,a,b):return donor_leg(d,case["day"],dict(code=donor,origin=a,destination=b))
 with conn(DATA/"research"/"research.sqlite") as d:
  clips=[]
  for k,(a,b) in enumerate(zip(st,st[1:])):
   seq=[a[1],*via.get(k,[]),b[1]]
   if len(set(seq))!=len(seq):raise ValueError("invalid repeated station in through leg")
   parts=[don(d,x,y) for x,y in zip(seq,seq[1:])]
   leg=through(parts)
   if not leg:return None,None,{"status":"through_cut_not_identical","leg":k,"donor":donor}
   clips.append({"clips":leg})
  build=round(time.monotonic()-start,3)
  def test(legs,label):
   p={"day":case["day"],"run":case["run"],"legs":legs}
   ts=time.monotonic();v=verify(p)
   bad=[l for l in v["legs"] if not l["strict"]]
   trace.append({"candidate":label,"held_legs":[[l["index"],l["reason"]] for l in bad],"compatible_calls":v["station_seams_compatible"],"native_s":round(time.monotonic()-ts,3)})
   return p,v,bad
  p,v,bad=test(clips,donor)
  for i in [l["index"] for l in bad]:
   a,b=st[i][1],st[i+1][1]
   # Historical geometry is a hypothesis, not proof. Only exact stop pairs,
   # capped alternatives, native time, topology and all other seams unchanged.
   choices=d.execute("select id,edges from leg where origin=? and destination=? and edges is not null order by id limit 8",(a,b)).fetchall()
   seen={json.dumps(p["legs"][i]["clips"],separators=(",",":"))}
   for key,raw in choices:
    path=json.loads(raw);sig=json.dumps(path,separators=(",",":"))
    if not path or sig in seen:continue
    seen.add(sig)
    trial=p["legs"].copy();trial[i]={"clips":path}
    pn,vn,bn=test(trial,{"historical_leg":key})
    if vn["station_seams_compatible"] and {x["index"] for x in bn} < {x["index"] for x in bad}:
     p,v,bad=pn,vn,bn
     break
  return p,v,{"status":"tested","donor":donor,"intermediate_not_booked":via,"assembly_s":build,"attempts":trace}
