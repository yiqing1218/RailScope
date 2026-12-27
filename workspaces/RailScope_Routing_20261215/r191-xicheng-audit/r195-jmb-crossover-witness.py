from pathlib import Path
exec((Path(__file__).resolve().parent.parent/"r90_probe.py").read_text("utf8").split("for name")[0])
from collections import defaultdict
import heapq,json,hashlib
from pathlib import Path
root=Path(__file__).resolve().parent
saved={}
target={"sui":"7842a724-a4b0-56a2-96b4-b9e4dfd526c0","ha":"a045c2bb-0eee-5b4b-bef6-15217376a7eb"}
edges={}; node={}
for eid,a,z,d,f,r,cls,ref,x,y,u,v in c.execute("""
select d.id,d.from_node,d.to_node,d.meters,d.forward,d.reverse,e.class,e.source_ref,na.longitude,na.latitude,nz.longitude,nz.latitude
from spatial s cross join geometry g on g.rowid=s.rowid join entity e on e.id=g.entity_id join edge d on e.id=d.id
join node na on na.id=d.from_node join node nz on nz.id=d.to_node
where s.min_x<130.65 and s.max_x>130.12 and s.min_y<46.97 and s.max_y>46.64 and e.kind='rail' and e.status='operating' and e.class not in ('unknown','freight','spur')
"""):
 edges[eid]=(a,z,d,f,r,cls,ref);node[a]=(x,y);node[z]=(u,v)
membership={key:{e for (e,) in c.execute('select member_id from line_member where line_id=?',(line,)) if e in edges} for key,line in target.items()}
print('edges/membership',len(edges),{k:len(v) for k,v in membership.items()},flush=True)
lanes={}
for gate in ("sui","ha"):
 arrive=defaultdict(list);leave=defaultdict(list)
 for e in membership[gate]:
  a,z,d,f,r,cl,ref=edges[e]
  if f:arrive[z].append((e,a));leave[a].append((e,z))
  if r:arrive[a].append((e,z));leave[z].append((e,a))
 lanes[gate]=(arrive,leave)
adj=defaultdict(list)
for e,(a,z,d,f,r,cl,ref) in edges.items():
 if cl!="crossover" or e in membership["sui"] or e in membership["ha"]:continue
 if f:adj[a].append((d,e,z))
 if r:adj[z].append((d,e,a))
nodeRefs={k:v for k,v in c.execute("select id,source_ref from node where longitude between 130.12 and 130.65 and latitude between 46.64 and 46.97")}
rawGate=c.execute("select relation_ref from source_relation_member where member_ref='osm:node:2185005492'").fetchall()
for A,Z in [('ha','sui'),('sui','ha')]:
 arrives=lanes[A][0]; leaves=lanes[Z][1]; found=[]
 for start,es in arrives.items():
  for ei,prev in es:
   pq=[(0,prev,start,(),(start,))]; seen=set()
   while pq:
    dist,p,n,path,nodes=heapq.heappop(pq)
    if (p,n) in seen:continue
    seen.add((p,n))
    if n in leaves:
     for e,z in leaves[n]:
      a=node[p];m=node[n];b0=node[z]
      dot=(m[0]-a[0])*(b0[0]-m[0])*.46+(m[1]-a[1])*(b0[1]-m[1])
      if z!=p and e!=ei and dot>=0 and path:found.append((dist,ei,path,e,nodes))
    for d,e,z in adj[n]:
     if z==p or z in nodes or dist+d>600 or len(path)>=3:continue
     a=node[p];m=node[n];b0=node[z]
     dot=(m[0]-a[0])*(b0[0]-m[0])*.46+(m[1]-a[1])*(b0[1]-m[1])
     if dot < 0:continue
     heapq.heappush(pq,(dist+d,n,z,path+(e,),nodes+(z,)))

 found.sort(key=lambda r:r[0]); unique={}
 for d,i,mid,z,nn in found:
  unique.setdefault(mid,dict(meters=round(d,2),ingress=edges[i][-1],via=[edges[k][-1] for k in mid],egress=edges[z][-1],
                       rail_edge_ids=[i,*mid,z],topology_nodes=list(nn),osm_nodes=[nodeRefs.get(k) for k in nn]))
 saved[A+'>'+Z]=list(unique.values())
 print(A+'>'+Z,len(unique),list(unique.values())[:3])
doc=dict(graph='china-osm-202609-v3',scope='operating canonical directed edges; crossover-only <= 3 clips, <= 600 meters; not railway interlocking or date-specific train route',
         source_sha256=hashlib.sha256((Path('D:/RailScope/data/processed/railscope-next/packs/china-osm-202609-v3/manifest.json')).read_bytes()).hexdigest(),
         line_ids=target,station_source_node='osm:node:2185005492',station_source_relations=rawGate,witness=saved)
assert all(any('osm:way:1082701734' in row['via'] for row in results) for results in saved.values())
(root/'R195-jmb-crossover-witness.json').write_text(json.dumps(doc,ensure_ascii=False,indent=1)+"\n",encoding='utf8')
