"""Infer corridor families from the booked calls, before using stored geometry."""
from collections import defaultdict
from functools import lru_cache
from math import asin,cos,sin,sqrt,radians,isfinite

@lru_cache(maxsize=100000)
def operating_lines(db,member):
 if not member:return ()
 return tuple(db.execute("""select distinct j.id,j.name
 from line_member m join entity j on j.id=m.line_id
 where m.member_id=? and j.kind='line' and j.class='railway'
 and j.status in ('operating','unknown') order by j.name,j.id""",(member,)))

def station_lines(db,rail_id):
 rows=operating_lines(db,rail_id)
 return {k:n for k,n in rows if n and not n.startswith(("(原)","（原）"))}

def station_centroid(db,rail):
 if not rail:return None
 x=db.execute("select (min_x+max_x)/2,(min_y+max_y)/2 from geometry where entity_id=?",(rail,)).fetchone()
 return x if x and all(isfinite(n) for n in x) and -180<=x[0]<=180 and -90<=x[1]<=90 else None

def lower_bound_m(a,b):
 if not a or not b:return None
 x,y,u,v=map(radians,(*a,*b))
 k=sin((v-y)/2)**2+cos(y)*cos(v)*sin((u-x)/2)**2
 return 12742000*asin(sqrt(max(0,min(1,k))))

def classify(stops,members,coords):
 residues=[]
 for i,(left,right) in enumerate(zip(stops,stops[1:])):
  a,b=members[i],members[i+1]
  shared=sorted(a.keys()&b.keys(),key=lambda k:(a[k],k))
  clock=right[3]-left[4] if right[3] is not None and left[4] is not None else None
  straight=lower_bound_m(coords[i],coords[i+1])
  # Geodesic/time can disprove a plausible data pair, not prove a railway path.
  too_short=bool(straight is not None and clock is not None and clock>0 and straight*3.6>clock*500)
  if not a or not b: mode="unresolved_station_lines"
  elif shared:mode="same_line"
  else:mode="line_change"
  if clock is None or clock<=0 or too_short: mode="clock_review"
  residues.append(dict(index=i,from_station=left[2],to_station=right[2],mode=mode,
   seconds=clock,straight_line_m=round(straight,1) if straight is not None else None,
   shared_line_ids=shared,shared_lines=sorted({a[k] for k in shared}),
   origin_lines=sorted(set(a.values())),destination_lines=sorted(set(b.values()))))
 return residues

def blocks(modes):
 """Only successive windows with a common set of line identities share one row."""
 out=[]
 for x in modes:
  common=set(x['shared_line_ids'])
  if x['mode']=="same_line":
   if out and out[-1]["mode"]=="same_line":
    y=out[-1]
    inter=common&set(y['line_ids'])
    if inter:
     y['line_ids']=sorted(inter);y['last_interval']=x['index'];y['to']=x['to_station']
     y['lines']=sorted(set(y['lines'])&set(x['shared_lines']))
     continue
   out.append(dict(mode="same_line",first_interval=x['index'],last_interval=x['index'],
      line_ids=sorted(common),lines=x['shared_lines'],**{'from':x['from_station'],'to':x['to_station']}))
  else:
   out.append(dict(mode=x['mode'],first_interval=x['index'],last_interval=x['index'],
    origin_lines=x['origin_lines'],destination_lines=x['destination_lines'],**{'from':x['from_station'],'to':x['to_station']}))
 return out

def line_predicate(db,graph,line,terminal_edges):
 """Exact signed stop tracks may be station leads; the interior stays on one named line."""
 terminal=frozenset(terminal_edges)
 @lru_cache(None)
 def permitted(e):return e in terminal or (graph.mainline(e) and any(k==line for k,_ in operating_lines(db,e)))
 return permitted

def should_expand(window):
 return window['mode'] in ("line_change","unresolved_station_lines")


def signed_route_follows_line(db,graph,clips,corridors):
 """Outside short already signed station leads, a same-line donor may not detour."""
 if not clips:return False
 lengths=[];total=0.
 for e,d,a,b in clips:
  z=graph.edge(e)
  if not z:return False
  meters=abs(b-a)*z[4]
  lengths.append((e,z,total,meters));total+=meters
 for route in corridors:
  witnessed=False;failed=False
  for e,z,start,length in lengths:
   if graph.mainline(e) and any(k==route for k,_ in operating_lines(db,e)):
    witnessed=True
   elif (start+length<=1800 or total-start<=1800) and (
     z[8] in ("yard","siding","crossover") or z[9].get("service") in ("yard","siding","crossover")):
    continue
   else:
    failed=True;break
  if witnessed and not failed:return True
 return False


def change_call_candidates(modes):
    """A change may be on one side of a booked station, not at its centroid."""
    ans=[]
    for k,(a,b) in enumerate(zip(modes,modes[1:]),1):
        if a["mode"]!="same_line" or b["mode"]!="same_line":continue
        if set(a["shared_line_ids"])&set(b["shared_line_ids"]):continue
        if set(a["shared_lines"])&set(b["shared_lines"]):continue
        ans.append(dict(stop_seq=k,station=a["to_station"],
            inbound_lines=a["shared_lines"],outbound_lines=b["shared_lines"],
            evidence="disjoint line rows; actual switch may precede or follow the booked call"))
    return ans
