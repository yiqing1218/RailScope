"""Try explicit stop_area train-stop nodes rather than station centroids/siding exemptions."""
import itertools,json,pathlib,sys
from wide_pilot import Graph,conn,DB,DATA,SCOPE
def joins(graph,a,b):
 return bool(graph.metrics([a,b],86400))
def station_ports(graph,station):
 g=graph.g
 this=g.execute("select source_ref from entity where id=? and kind='station'",(station,)).fetchone()
 if not this:return []
 q="""SELECT DISTINCT rel.relation_ref,mem.member_ref,n.id FROM source_relation_member rel
 JOIN source_object a ON a.ref=rel.relation_ref
 JOIN source_relation_member mem ON mem.relation_ref=rel.relation_ref AND mem.role='stop'
 JOIN source_object o ON o.ref=mem.member_ref JOIN node n ON n.source_ref=mem.member_ref
 WHERE rel.member_ref=? AND json_extract(a.tags,'$.public_transport')='stop_area'
 AND json_extract(o.tags,'$.public_transport')='stop_position' AND json_extract(o.tags,'$.train')='yes'
 ORDER BY rel.relation_ref,mem.member_ref,n.id"""
 out=[]
 for rel,source,node in g.execute(q,(this[0],)):
  options=[(e,d) for e,d in graph.arcs(node)]
  for (ae,outd),(de,dd) in itertools.product(options,repeat=2):
   ad=not outd
   if graph.track(ae,ad) and graph.track(de,dd) and graph.transfer(ae,de,node):
    out.append((rel,source,node,[ae,ad,float(not ad),float(ad)],[de,bool(dd),float(not dd),float(dd)]))
 return out
def solve(g,b,v):
 graph=Graph(g)
 rails=[]
 with conn(DB) as d:
  for st in b["stops"]:
   rails.append(d.execute("select rail_id from station where id=?",(st[1],)).fetchone()[0])
 failed=[i for i,l in enumerate(v["legs"]) if not l["strict"]]
 assert len(failed)==2 and failed[0]+1==failed[1]
 i=failed[0]
 legs=[z["clips"] for z in b["pilot"]["legs"]]
 l,r=legs[i][0],legs[i+1][-1]
 left=[l[0],l[1],0,l[2]];right=[r[0],r[1],r[3],1]
 seconds=[v["legs"][j]["scheduled_seconds"] for j in failed]
 nodes=station_ports(graph,rails[i+1]);out=[]
 for rel,raw,node,arr,dep in nodes:
  a=graph.search(left,[arr[0],arr[1],arr[3],arr[2]],seconds[0],None,20000)
  z=graph.search([dep[0],dep[1],dep[3],dep[2]],right,seconds[1],None,20000)
  if a and z and joins(graph,a[-1],z[0]) and graph.metrics(a,seconds[0]) and graph.metrics(z,seconds[1]):
   legs[i:i+2]=[a,z]
   return {"state":"graph_candidate_with_explicit_train_stop","day":b["day"],"run":b["run"],"legs":[{"clips":c} for c in legs],"witness":{"stop_area":rel,"source_stop":raw,"canonical_node":node,"stop_seq":i+1,"station":b["stops"][i+1][2],"compared":out,"candidate_count":len(nodes)}}
  out.append([raw,bool(a),bool(z)])
 return {"state":"no_joint_passenger_stop_candidate","station":b["stops"][i+1][2],"options_checked":out}
if __name__=="__main__":
 b,v,p=(json.loads(pathlib.Path(x).read_bytes()) for x in sys.argv[1:]);b["pilot"]=p
 with conn(DATA/"packs"/SCOPE/"canonical.sqlite") as g:r=solve(g,b,v)
 with pathlib.Path("G7842-native-proposal-explicit-stop-v2.json").open("x",encoding="utf-8") as f:json.dump(r,f,separators=(",",":"))
 print(json.dumps({k:x for k,x in r.items() if k!="legs"},ensure_ascii=False))
