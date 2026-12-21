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


def approach_seed(graph,clips,arrival,meters=12000):
    """Hold the signed distant portion; reopen only this station's approach."""
    if not clips:return None
    chosen=None
    walked=0.
    it=range(len(clips)-1,-1,-1) if arrival else range(len(clips))
    for i in it:
        e,d,a,b=clips[i]
        z=graph.edge(e)
        if not z:return None
        length=z[4]*abs(b-a)
        if walked+length/2>meters:break
        if graph.track(e,d):
            f=(a+b)/2
            retained=[*clips[:i],[e,d,a,f]] if arrival else [[e,d,f,b],*clips[i+1:]]
            chosen=((e,bool(d),f),retained)
        walked+=length
    return chosen

def local_through_candidates(graph,incoming,outgoing,arrivals,departures,left_s,right_s,limit=1150,port_limit=24,frontier_cls=Reach):
    l=approach_seed(graph,incoming,True);r=approach_seed(graph,outgoing,False)
    if not l or not r or min(left_s,right_s)<=0:return [],{"status":"outer_cut_not_proven"}
    lc,head=l;rc,tail=r
    # Exact signed stop cuts can be supplied by either validated neighbor.
    # Never switch directions without the separate scheduled reversal gate.
    a=frontier_cls(graph,{lc:'retained_outer_arrival'},left_s,False,limit)
    b=frontier_cls(graph,{rc:'retained_outer_departure'},right_s,True,limit)
    now_l=cut(incoming[-1],True);now_r=cut(outgoing[0],False)
    ports=list(dict.fromkeys([now_r,now_l,*sorted(arrivals.keys()&departures.keys()),*sorted(departures),*sorted(arrivals)]))
    hits=[];p_in=0;p_out=0
    for q in ports[:port_limit]:
        ll=(incoming,"preserved_arrival") if q==now_l else a.path(q)
        rr=(outgoing,"preserved_departure") if q==now_r else b.path(q)
        p_in+=ll is not None;p_out+=rr is not None
        if not ll or not rr or (q==now_l and q==now_r):continue
        if cut(ll[0][-1],True)!=q or cut(rr[0][0],False)!=q:continue
        x=ll[0] if q==now_l else head+ll[0]
        y=rr[0] if q==now_r else rr[0]+tail
        hits.append((x,y,dict(cut=q,arrived_contact=arrivals.get(q),departed_contact=departures.get(q),
                              left_outer=lc,right_outer=rc)))
    return hits,dict(status="local_change_approach",examined=min(port_limit,len(ports)),paired=len(hits),
                     arrivals=p_in,departures=p_out,forward_states=len(a.visited),reverse_states=len(b.visited),
                     limited=[a.limited,b.limited])

def cut(clip,arrival):
    return clip[0],bool(clip[1]),float(clip[3 if arrival else 2])
