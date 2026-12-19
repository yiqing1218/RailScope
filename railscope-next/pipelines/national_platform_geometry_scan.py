"""Read-only geometry audit for the contacts discovered by the Phase 02 inventory."""
import argparse,collections,csv,functools,json,math,sqlite3
from pathlib import Path
from shapely import from_wkb
from shapely.geometry import Point,LineString
from shapely.ops import nearest_points,transform

def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument('--pack',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
 a=p.parse_args();o=a.out.resolve(); c=sqlite3.connect(a.pack.resolve().as_uri()+'?mode=ro',uri=True)
 source=json.loads((o/'platform-berth-ports.json').read_text('utf8')); C=collections.defaultdict(set)
 for rr in source:
  for opts,st in [('departures','a'),('arrivals','z')]:
   C[rr[st]].update(tuple(q) for q in rr[opts])
 def scal(v):return str(v).strip()
 @functools.lru_cache(None)
 def way(e):
  it=c.execute("select g.wgs84_wkb,o.tags from geometry g join entity e on e.id=g.entity_id left join source_object o on o.ref=e.source_ref where e.id=?",(e,)).fetchone()
  if not it or not it[0]:return None,{}
  return from_wkb(it[0]),json.loads(it[1] or '{}')
 @functools.lru_cache(None)
 def audit(e,di,f,src):
  L,t=way(e)
  if L is None or L.geom_type!='LineString' or L.length==0:return 'unavailable_rail_geometry',[]
  center=L.interpolate(f,normalized=True);x,y=center.x,center.y;m=111320*math.cos(math.radians(y))
  def shift(u,v,z=None):
   if hasattr(u,'__iter__'):return ([(a-x)*m for a in u],[(b-y)*111320 for b in v])
   return ((u-x)*m,(v-y)*111320)
  LL=transform(shift,L);mid=LL.project(Point(0,0));pos=[LL.interpolate(max(0,min(LL.length,mid+k))) for k in (-7,0,7)]
  pfs=[]; obs=collections.defaultdict(list)
  for k,kind,raw,j in c.execute("""select en.source_ref,en.kind,g.wgs84_wkb,o.tags
   from spatial s cross join geometry g on s.rowid=g.rowid join entity en on en.id=g.entity_id left join source_object o on o.ref=en.source_ref
   where s.min_x<=? and s.max_x>=? and s.min_y<=? and s.max_y>=?
   and (en.class='platform' or (en.kind='rail' and en.status='operating')) and g.wgs84_wkb is not null""",
   (x+.0007,x-.0007,y+.00055,y-.00055)):
   z=from_wkb(raw)
   if z.is_empty:continue
   q=transform(shift,z);jt=json.loads(j or '{}')
   if kind=='rail':
    ta=t.get('layer','0');tb=jt.get('layer','0')
    if k!=src and ta==tb:obs[k].append(q)
   elif q.geom_type in ('Polygon','MultiPolygon','LineString','MultiLineString'):
    if t.get('layer','0')==jt.get('layer','0') and q.distance(pos[1])<=18:pfs.append((k,q))
  evid=[]
  for k,Q in pfs:
   dd=[Q.distance(v) for v in pos]
   if min(dd)<.55:
    evid.append([k,'overlap_or_geometry_conflict',round(dd[1],2),[]]);continue
   if max(dd)>18:continue
   cuts=[LineString(nearest_points(v,Q)).difference(v.buffer(.35)) for v in pos]
   blockers=sorted({ref for ref,ls in obs.items() if any(l.intersects(sl) for l in ls for sl in cuts)})
   evid.append([k,'intervening_coplanar_track' if blockers else 'direct_geometry_candidate',round(dd[1],2),blockers])
  if any(a[1]=='direct_geometry_candidate' for a in evid):status='direct_geometry_candidate'
  elif any(a[1]=='intervening_coplanar_track' for a in evid):status='intervening_coplanar_track'
  elif evid:status='overlap_or_geometry_conflict'
  else:status='missing_platform_geometry'
  return status,sorted(evid,key=lambda a:a[2])
 out={};ct=collections.Counter()
 for st,contacts in sorted(C.items()):
  if not contacts: continue
  arr=[]
  for f in sorted(contacts):
   stat,ev=audit(*f);ct[stat]+=1
   arr.append(dict(contact=f,status=stat,evidence=ev))
  out[st]=arr
 (o/'platform-geometry-evidence.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
 result=dict(geometry_checked_station_ids=len(out),station_contact_links=sum(ct.values()),unique_contacts=audit.cache_info().currsize,classification=dict(ct),official_routes_changed=0,scope='archived alternatives, geometry screening only. Direct candidates still require platform affiliation and actual service direction.')
 (o/'platform-geometry-summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
