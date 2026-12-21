"""Co-search approaches and departures at one evidenced passenger berth."""
from wide_joint_frontier import Reach

def supports_turn(graph,arrive,depart,dwell):
 """Search eligibility only. The native whole-train verifier is final."""
 return bool(dwell and dwell>0 and arrive[0]==depart[0] and arrive[1]!=depart[1]
             and abs(arrive[2]-depart[2])<=1e-9 and 1e-8<arrive[2]<1-1e-8
             and graph.track(arrive[0],arrive[1]) and graph.track(depart[0],depart[1]))

def reversal_ports(graph,arrivals,departures,dwell):
 """A signed dated station cut can seed the opposite movement, never a guessed coordinate."""
 options={}
 for cut,who in arrivals.items():
  e,d,f=cut
  d=bool(d);f=float(f);q=(e,d,f);op=(e,not d,f)
  if supports_turn(graph,q,op,dwell):options.setdefault(q,[who,departures.get(op)])
 for cut,who in departures.items():
  e,d,f=cut
  d=bool(d);f=float(f);q=(e,not d,f);op=(e,d,f)
  if supports_turn(graph,q,op,dwell):options.setdefault(q,[arrivals.get(q),who])
 return sorted(options.items(),key=lambda t:(not all(t[1]),not graph.mainline(t[0][0]),t[0]))

def verified_joint_candidates(graph,left,right,arrivals,departures,dwell,left_s,right_s,limit=5500,port_limit=48,frontier_cls=Reach):
 """Each outer frontier is searched once, then paired on the same station cut."""
 if not left or not right or not dwell or dwell<=0 or min(left_s,right_s)<=0:return [],dict(status="missing_boundary_or_positive_station_dwell")
 ps=reversal_ports(graph,arrivals,departures,dwell)
 a=frontier_cls(graph,dict(left),left_s,False,limit)
 b=frontier_cls(graph,dict(right),right_s,True,limit)
 picks=[];n_in=n_out=0
 for q,(first,last) in ps[:port_limit]:
  e,d,f=q; opposite=(e,not d,f)
  lp,rp=a.path(q),b.path(opposite)
  n_in+=lp is not None;n_out+=rp is not None
  if not lp or not rp:continue
  if (lp[0][-1][0],bool(lp[0][-1][1]),lp[0][-1][3])!=q:continue
  if (rp[0][0][0],bool(rp[0][0][1]),rp[0][0][2])!=opposite:continue
  picks.append((lp[0],rp[0],dict(cut=list(q),reverse_departure=list(opposite),arrival_reference=first,departure_reference=last,arrival_outer=lp[1],departure_outer=rp[1])))
 return picks,dict(status="joint_search",candidate_berths=len(ps),examined=min(port_limit,len(ps)),arrivals=n_in,departures=n_out,paired=len(picks),forward_states=len(a.visited),reverse_states=len(b.visited),limited=[a.limited,b.limited])
