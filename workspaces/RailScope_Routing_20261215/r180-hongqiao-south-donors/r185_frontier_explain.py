"""Diagnose global termination separately from pairwise availability."""
from collections import Counter
from frontier_exact import dp as base
def dp(layers,compatible,score):
 out=base(layers,compatible,score)
 if out['status']!='no_valid' or not out['frontier']:return out
 stop=len(out['frontier'])-1
 if stop==0:return out|{'first_failed_seq':0,'cause':'no_admitted_first_leg'}
 # Forward/backward port-reachability without the no-repeated-track constraint
 # is an upper bound, never published as a route.
 live=layers[0]; trend=[len(live)]
 for layer in layers[1:]:
  live=[p for p in layer if any(compatible(a[-1],p[0]) for a in live)]
  trend.append(len(live))
 report=dict(first_failed_seq=stop,port_only_frontier=trend)
 def desc(v):return {'edge':v[0],'direction':v[1],'fraction':v[2]}
 state={(None,frozenset())}
 for i,layer in enumerate(layers[:stop+1]):
  nxt=set();bad=Counter();bounds=set();expect=set();witness=set()
  future={v[0] for q in layers[i+1:] for p in q for v in p}
  for last,past in state:
   if last:bounds.add((last[0],last[1],last[3]))
   for p in layer:
    first,end=p[0],p[-1]; expect.add((first[0],first[1],first[2]))
    if last and not compatible(last,first):
     bad['incompatible_or_mismatched_directed_port']+=1;continue
    aa={v[0] for v in p}; allowed={first[0]} if last and last[:2]==first[:2] and abs(last[3]-first[2])<=1e-7 else set()
    repeated=past & (aa-allowed)
    if repeated:
     bad['same_track_visited_earlier']+=1;witness.update(repeated);continue
    nxt.add((end,(past|aa)&future))
  if not nxt:
   report.update(rejection_histogram=dict(bad),surviving_incoming_ports=list(map(desc,sorted(bounds))),requested_departure_ports=list(map(desc,sorted(expect))),repeated_track_ids=sorted(witness));break
  if len(nxt)>200000:break
  state=nxt
 return out|report
