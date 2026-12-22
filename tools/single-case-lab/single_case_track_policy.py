"""Track ranking for the six-stage RailScope workbench; not a dispatch rule."""
from functools import lru_cache
import json
from pathlib import Path
from wide_pilot import Graph

class SixStepGraph(Graph):
 @lru_cache(None)
 def mainline(self,e):
  z=self.edge(e)
  return bool(z and z[8] in ("conventional","high_speed") and
              z[9].get("usage") in (None,"main") and not z[9].get("service"))

 @lru_cache(None)
 def source_endpoint(self,n):
  hit=self.g.execute("select source_ref from node where id=?",(n,)).fetchone()
  return hit[0].removeprefix("osm:node:") if hit and hit[0].startswith("osm:node:") else None

 def transfer(self,a,b,n):
  if super().transfer(a,b,n):return True
  if a==b or not self.edge(a) or not self.edge(b):return False
  role,degree=self.junction(n)
  if role.get("railway") in ("railway_crossing","crossing","diamond_crossing","level_crossing") or role.get("crossing")=="diamond":return False
  p=_split_node_evidence()
  if p and n==p.get("old_node") and {a,b}==set(p.get("edges",[])):
   records={"osm:way:"+str(w["id"]):w for w in p.get("old_ways",[])}
   verified=True
   for z in (a,b):
    e=self.edge(z);w=records.get(e[5]);raw=self.g.execute("select node_ids from source_way where osm_id=?",(w["id"],)).fetchone() if w else None
    verified &= bool(w and raw and json.loads(raw[0])==w["nodes"] and e[6:8]==("operating","rail") and e[9].get("usage")=="main" and not e[9].get("service"))
   t=self.tangent_dot(a,b,n)
   if verified and t is not None and t<=-.9986295347545738:return True
  source=_endpoint_evidence()
  k=self.source_endpoint(n)
  for kind,threshold in (("straight",-.9986295347545738),("cross",-.9659258262890683),("siding",-.9659258262890683),("named_link",-.984807753012208)):
   pair=source.get(kind,{}).get(k)
   if not pair:continue
   if {self.edge(z)[5] for z in (a,b)}!={"osm:way:"+str(i) for i in pair}:continue
   t=self.tangent_dot(a,b,n)
   if t is not None and t<=threshold:return True
  return False

 def track(self,e,d,retained=False):
  z=self.edge(e)
  if not z or z[8]=="unknown":return None
  if (z[8] in ("yard","siding") or z[9].get("service") in ("yard","siding")) and z[9].get("service")!="spur":
   if z[6:8]!=("operating","rail") or not z[2 if d else 3] or z[8] in ("industrial","freight","spur") or z[9].get("usage") in ("industrial","military"):return None
   raw=z[9].get("maxspeed:forward" if d else "maxspeed:backward",z[9].get("maxspeed",""))
   speed=float(raw) if isinstance(raw,str) and raw.isdecimal() and float(raw)>0 else 45.
   return (z[0],z[1],z[4],min(speed,350.)) if d else (z[1],z[0],z[4],min(speed,350.))
  return super().track(e,d,retained)


@lru_cache(None)
def _endpoint_evidence():
 p=Path(__file__).resolve().parent/'native-verify-7118e5d/railscope-next/crates/core/src/operations/d2292_mainline_source_evidence.json'
 return json.loads(p.read_bytes()) if p.exists() else {}

@lru_cache(None)
def _split_node_evidence():
 p=Path(__file__).resolve().parent/'native-verify-7118e5d/railscope-next/crates/core/src/operations/reviewed_split_node_continuity.json'
 return json.loads(p.read_bytes()) if p.exists() else {}
