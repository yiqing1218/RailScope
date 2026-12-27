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
  # Labels identify facilities but do not authorize or prohibit a physical transfer.
  if a==b:return False
  x,y=self.edge(a),self.edge(b)
  if not x or not y or n not in x[:2] or n not in y[:2]:return False
  if x[0]==x[1] or y[0]==y[1]:return False
  if not x[2 if x[1]==n else 3] or not y[2 if y[0]==n else 3]:return False
  dot=self.tangent_dot(a,b,n)
  if dot is None or dot>0.5:return False
  role,_=self.junction(n)
  if role.get("railway") in ("railway_crossing","crossing","diamond_crossing","level_crossing") or role.get("crossing")=="diamond":
   return self.diamond_straight(a,b,n)
  # A four-arm geometric crossing with no positive switch evidence is not an actual turn.
  if role.get("railway")!="switch":
   ids=[e for e, in self.g.execute("select id from edge where from_node=? UNION select id from edge where to_node=?",(n,n)) if self.edge(e) and self.edge(e)[6:8]==("operating","rail")]
   if len(ids)==4:
    rays=[self.tangent_25(e,n) for e in ids]
    if any(z is None for z in rays):return False
    def op(i,j):return rays[i][0]*rays[j][0]+rays[i][1]*rays[j][1]
    crossing=any(op(i,j)<=-.984807753012208 and op(k,l)<=-.984807753012208 and abs(op(i,k))<.9659258262890683 for i,j,k,l in ((0,1,2,3),(0,2,1,3),(0,3,1,2)))
    if crossing and dot>-.984807753012208:return False
  return True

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
