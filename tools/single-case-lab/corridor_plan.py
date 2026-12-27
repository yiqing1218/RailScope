"""One specified line-change sequence, with both frontiers and port provenance."""
import collections,math
from role_graph import NativeRoleGraph
from wide_pilot import conn,DATA,SCOPE,DB
from wide_joint_frontier import Reach,lines,signed_contacts,terminal_platform_cuts
def linear_chain(graph,edges,start):
 pe=collections.defaultdict(list)
 for e in sorted(edges):
  a,b=graph.edge(e)[:2]
  if a==b:return None
  pe[a].append((e,b,True));pe[b].append((e,a,False))
 if start not in pe or len(pe[start])!=1 or any(len(v)>2 for v in pe.values()):return None
 seen=set();n=start;out=[]
 while True:
  following=[(e,z,d) for e,z,d in pe[n] if e not in seen]
  if not following:break
  if len(following)!=1:return None
  e,n,forward=following[0];seen.add(e);out.append([e,forward,float(not forward),float(forward)])
 return out if len(seen)==len(edges) else None
def ordered_connectors(graph,seg,near):
 nbr=collections.Counter(n for e in seg for n in graph.edge(e)[:2])
 score=lambda xy:math.hypot((xy[0]-near[0])*math.cos(math.radians(near[1])),xy[1]-near[1])
 choices=[]
 for n,k in nbr.items():
  if k!=1:continue
  q=graph.g.execute("select longitude,latitude from node where id=?",(n,)).fetchone()
  if q is not None:choices.append((score(q),n))
 for _,n in sorted(choices):
  p=linear_chain(graph,seg,n)
  if p and sum(graph.track(a,b) is not None for a,b,_,_ in p)==len(p) and graph.metrics(p,86400):
   if len(p)==1:p[0][2],p[0][3]= (.25,.75) if p[0][1] else (.75,.25)
   else:p[0][2]=.25 if p[0][1] else .75;p[-1][3]=.75 if p[-1][1] else .25
   yield p
def fuse(parts):
 out=[]
 for c in parts:
  if out and out[-1][:2]==c[:2] and abs(out[-1][3]-c[2])<1e-7:out[-1][3]=c[3]
  else:out.append(list(c))
 return out
def eid(g,raw):
 return {e for e, in g.execute("select m.member_id from line_member m join edge e on e.id=m.member_id where m.line_id=(select id from entity where source_ref=? and kind='line')",(raw,))}
def solve(b,spec,start_evidence,end_evidence):
 stops=b["stops"];ensure=len(stops)==3
 if not ensure:return {"state":"requires_three_call_window"}
 day=b["day"]
 with conn(DATA/"packs"/SCOPE/"canonical.sqlite") as g,conn(DB) as d:
  graph=NativeRoleGraph(g);seg=eid(g,spec["connector_relation"]);ingress=eid(g,spec["arrival_relation"]);last=eid(g,spec["destination_relation"])
  if not seg or not last:return {"state":"line_relation_unmapped"}
  src=signed_contacts(d,stops[0][1],day,False)
  dest_ways={int(graph.edge(k)[5].split(":")[-1]) for k in last if graph.edge(k)[5].startswith("osm:way:")}
  cand=terminal_platform_cuts(graph,end_evidence,dest_ways,max_alignment_error_m=spec.get("terminal_alignment_m",1.5))
  west=terminal_platform_cuts(graph,[z for z in start_evidence if z["longitude"]<spec["station_x_limit"]])
  mid_loc=d.execute("select x,y from station where id=?",(stops[1][1],)).fetchone()
  a,bb=(s[3]-p[4] for p,s in zip(stops,stops[1:]))
  inbound=Reach(graph,src,a)
  inbound_paths={c:q for c in west if (q:=inbound.path(c)) and any(e[0] in ingress for e in q[0])}
  options=[];reasons=[]
  if not mid_loc or not all(t is not None for t in mid_loc):return {"state":"station_location_unknown"}
  for conn_chain in ordered_connectors(graph,seg,mid_loc):
   a1=(conn_chain[0][0],conn_chain[0][1],conn_chain[0][2]);b1=(conn_chain[-1][0],conn_chain[-1][1],conn_chain[-1][3])
   link_end_forward=Reach(graph,{b1:"required_connector"},bb)
   usable={cut:e for cut,e in cand.items() if link_end_forward.path(cut)}
   reasons.append({"ordered_link_edges":len(conn_chain),"terminal_cuts":len(cand),"independent_forward_terminal":len(usable)})
   if not usable:continue
   # All admissible target tracks seed a single reverse search. Train directions are not inverted.
   terminal_reverse=Reach(graph,usable,bb,True)
   verified_last=terminal_reverse.path(b1)
   if not verified_last:continue
   station_back=Reach(graph,{a1:"required_connector"},bb,True)
   for c,pre in sorted(inbound_paths.items()):
    before=station_back.path(c)
    if not before:continue
    leg=fuse(before[0]+conn_chain+verified_last[0])
    m=graph.metrics(leg,bb)
    if not m or not graph.metrics([pre[0][-1],leg[0]],86400):continue
    if not any(e[0] in last for e in leg):continue
    options.append({"day":day,"run":b["run"],"legs":[{"clips":pre[0]},{"clips":leg}],"evidence":{"station_platform":west[c],"terminal_platform":verified_last[1],"origin_signed_witness":pre[1],"required_connector":spec["connector_relation"]},"metrics":[graph.metrics(pre[0],a),m],"named_lines":[lines(g,pre[0]),lines(g,leg)],"search_states":{"arrival":len(inbound.visited),"forward_terminal":len(link_end_forward.visited),"reverse_terminal":len(terminal_reverse.visited),"reverse_station_side":len(station_back.visited)}})
  if options:
   return options[0]|{"state":"candidate_for_native_verify","equivalent_candidates":len(options),"directions_attempted":reasons}
  return {"state":"no_joined_candidate","run":b["run"],"directions_attempted":reasons,"west_cut_count":len(west),"inbound_legal_west_cuts":len(inbound_paths)}
