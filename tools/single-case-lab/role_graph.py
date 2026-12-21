from wide_pilot import Graph
class NativeRoleGraph(Graph):
 def track(self,e,d,retained=False):
  a=super().track(e,d,retained)
  if a:return a
  q=self.edge(e)
  if not q or not q[2 if d else 3] or q[6:8]!=("operating","rail"):return None
  if q[8] not in ("high_speed","conventional") or q[9].get("service")!="siding" or q[9].get("railway:traffic_mode")!="passenger" or q[9].get("usage") in ("industrial","military"):return None
  s=q[9].get("maxspeed:forward" if d else "maxspeed:backward",q[9].get("maxspeed",""))
  s=float(s) if isinstance(s,str) and s.isdecimal() and float(s)>0 else (250 if q[8]=="high_speed" else 120)
  return (q[0],q[1],q[4],min(s,350)) if d else (q[1],q[0],q[4],min(s,350))
