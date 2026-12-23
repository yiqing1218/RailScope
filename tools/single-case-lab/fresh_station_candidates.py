"""Station boundary hypotheses from the selected graph, never from archived runs."""
import math

def boundary_candidates(graph,rail_id):
 db=graph.g
 station=db.execute("""SELECT g.min_x,g.max_x,g.min_y,g.max_y FROM geometry g
 JOIN entity e ON e.id=g.entity_id AND e.kind='station' AND e.class='rail_station'
 WHERE e.id=?""",(rail_id,)).fetchone()
 if not station:return []
 x0,x1,y0,y1=station;x=(x0+x1)/2;y=(y0+y1)/2
 ky=111195.0;kx=ky*max(.2,math.cos(math.radians(y)))
 on_polygon=max((x1-x0)*kx,(y1-y0)*ky)>20
 # Map the station area to existing track geometry. These are only candidates:
 # the native whole-route gate still validates both cuts and the timed train.
 radius=180 if on_polygon else 75
 d=radius/kx;h=radius/ky
 sql="""SELECT e.id FROM spatial s CROSS JOIN geometry g ON g.rowid=s.rowid
 CROSS JOIN entity e ON e.id=g.entity_id CROSS JOIN edge z ON z.id=e.id
 WHERE s.min_x<=? AND s.max_x>=? AND s.min_y<=? AND s.max_y>=?
 AND e.kind='rail' AND e.status='operating'"""
 out=[]
 for e, in db.execute(sql,(x1+d,x0-d,y1+h,y0-h)):
  z=graph.edge(e)
  if z[8] in ('yard','spur','industrial','freight') or z[9].get('usage') in ('industrial','military'):continue
  shape=graph.shape(e)
  if len(shape)<2:continue
  points=[((a-x)*kx,(b-y)*ky) for a,b in shape]
  lens=[math.dist(a,b) for a,b in zip(points,points[1:])]
  total=sum(lens)
  if total<=0:continue
  best=(float('inf'),0.); offset=0.
  for a,b,length in zip(points,points[1:],lens):
   if length<=0:continue
   dx,dy=b[0]-a[0],b[1]-a[1]
   w=max(0.,min(1.,-(a[0]*dx+a[1]*dy)/(length*length)))
   dist=math.hypot(a[0]+dx*w,a[1]+dy*w)
   best=min(best,(dist,(offset+length*w)/total));offset+=length
  gap,fraction=best
  if gap>radius or not .0001<fraction<.9999:continue
  for direction in (True,False):
   if graph.track(e,direction):
    out.append((gap,(e,direction,fraction)))
 out.sort()
 result=[(cut,f"station_geometry_hypothesis:{rank:03d}:{gap:.1f}m") for rank,(gap,cut) in enumerate(out[:24])]
 # Preserve every near-point hypothesis in its original rank. Only positive
 # mapped platform geometry and station-specific identity can add a track
 # cut missing from that set, never a wider radius or an inferred platform.
 from joint_platform_repair import station_platform_options
 try:
  candidates,_=station_platform_options(graph,(rail_id,x,y),require_explicit_identity=True)
 except ImportError:
  return result  # Optional geometry library unavailable: retain prior behavior.
 seen={(cut[0],cut[1]) for cut,_ in result}
 for e,d,f,source,gap,overlap in candidates:
  if (e,d) in seen:continue
  result.append(((e,d,f),f"mapped_passenger_platform_hypothesis:{source}:gap={gap:.1f}m:continuous={overlap:.1f}m"))
  seen.add((e,d))
 return result
