"""Read-only Deyang south seam audit. No route, map, or timetable is modified."""
import collections,heapq,itertools,json,math,sqlite3
from pathlib import Path
from shapely import from_wkb
from shapely.geometry import LineString
from shapely.ops import transform

here=Path(__file__).resolve().parent if __file__!='<stdin>' else Path.cwd()/'r191-xicheng-audit'
w=here.parent
base=w.parents[1]/'data'/'processed'/'railscope-next'
def ro(p):return sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
def read(p):return json.loads(p.read_text('utf-8-sig'))
src=read(w/'r108-sichuan'/'dyw-g2803-exact.json')
section=src['sections'][1]
pts=section['points']
steps=section['edge_steps']
ids=[v[1] for v in steps]+[steps[-1][2]]
pos={n:i for i,n in enumerate(ids)}
assert len(pts)==len(ids) and len(pos)==len(ids)
assert all(a[2]==b[1] for a,b in zip(steps,steps[1:]))
f=lambda x,y,z=None:((x-104.4)*95500,(y-31.1)*111195)
subset=lambda a,z:transform(f,LineString(pts[a:z+1]))
area=(max(q[0] for q in pts)+.014,min(q[0] for q in pts)-.014,max(q[1] for q in pts)+.014,min(q[1] for q in pts)-.014)
eligible={'high_speed','crossover','siding','yard'}
with ro(base/'packs'/'china-osm-202609-v3'/'canonical.sqlite') as db:
 edges=db.execute("""select ed.id,e.source_ref,e.class,e.status,ed.from_node,ed.to_node,ed.forward,ed.reverse,ed.meters,
 a.source_ref,z.source_ref,geo.wgs84_wkb
 from spatial sp cross join geometry geo on geo.rowid=sp.rowid join entity e on e.id=geo.entity_id
 join edge ed on ed.id=e.id join node a on a.id=ed.from_node join node z on z.id=ed.to_node
 where sp.min_x<=? and sp.max_x>=? and sp.min_y<=? and sp.max_y>=? and e.kind='rail' and e.status='operating'""",area).fetchall()
 print('loaded canonical',len(edges),flush=True)
 geom={eid:transform(f,from_wkb(wkb)) for eid,*_,wkb in edges}
 refs=collections.defaultdict(list)
 for eid,ref,*_ in edges:refs[ref].append(eid)
 node={}
 for _,_,_,_,a,z,*tail in edges:
  ar,zr=tail[-3:-1]
  for sid,r in [(a,ar),(z,zr)]:
   if r.startswith('osm:node:'):
    oid=int(r.split(':')[-1])
    if oid in pos:node[oid]=sid
 turn=-.05
 def allowed_shape(u,v):
  ax,ay=u.coords[-2]; bx,by=u.coords[-1]; cx,cy=v.coords[1]
  t=(bx-ax)*(cx-bx)+(by-ay)*(cy-by)
  return t>=turn*math.hypot(bx-ax,by-ay)*math.hypot(cx-bx,cy-by)
 def solve(i,j,include=frozenset()):
  original=subset(i,j)
  A,Z=node[ids[i]],node[ids[j]]
  x0,y0,x1,y1=original.bounds
  graph=collections.defaultdict(list)
  for eid,ref,k,st,a,z,q,r,met,*_ in edges:
   if k not in eligible and eid not in include:continue
   g=geom[eid]
   if g.geom_type!='LineString' or g.is_empty:continue
   # Limit work to local shapes; only endpoints with identical stable IDs can join.
   g0,h0,g1,h1=g.bounds
   if g0>x1+20 or h0>y1+20 or g1<x0-20 or h1<y0-20 or g.distance(original)>20:continue
   if q:graph[a].append((met,eid,z,g))
   if r:graph[z].append((met,eid,a,g.reverse()))
  counter=itertools.count()
  queue=[(0,next(counter),A,(),None)]
  seen=set()
  while queue:
   t,_,n,used,previous=heapq.heappop(queue)
   if n==Z:
    shape=LineString(list(itertools.chain.from_iterable(p.coords if k==0 else list(p.coords)[1:] for k,(_,p) in enumerate(used))))
    return {'distance_m':t,'canonical_edges':[x for x,p in used],'raw_geometry_length_m':original.length,
            'hausdorff_m':shape.hausdorff_distance(original),'delta_m':t-original.length}
   key=(n,used[-1][0] if used else None)
   if key in seen:continue
   seen.add(key)
   for d,eid,z,g in graph[n]:
    if any(x==eid for x,_ in used) or (previous is not None and not allowed_shape(previous,g)):continue
    # Matching source-port anchoring, not joining the shapes by distance.
    if t+d>original.length*1.3+350:continue
    heapq.heappush(queue,(t+d,next(counter),z,used+((eid,g),),g))
  return None
 # Each intermediate anchor is held fixed, so a parallel branch cannot silently substitute.
 bounds=[6,7,30,33,34,36,41,48,65,76,87,99,103,112,118,132,151,154,155]
 assert all(ids[i] in node for i in bounds)
 findings=[]
 for i,j in zip(bounds,bounds[1:]):
  found=solve(i,j)
  rec={'from_step':i,'to_step':j,'from_osm_node':ids[i],'to_osm_node':ids[j],
       'from_rs_node':node[ids[i]],'to_rs_node':node[ids[j]],'strict':found}
  findings.append(rec)
  print('checked',i,j,bool(found),flush=True)
 print('sections:',len(edges),len(findings),flush=True)
 for v in findings:
  fr=v['strict']
  print(v['from_step'],v['to_step'],None if not fr else (len(fr['canonical_edges']),round(fr['distance_m'],2),round(fr['hausdorff_m'],3)),flush=True)
 connector=refs['osm:way:1230072465']
 assert len(connector)==1
 oid=connector[0]
 normal=solve(154,155)
 pilot=solve(154,155,{oid})
 print('single class pilot',normal,pilot,flush=True)
 # Differential checks: preserve strict policy outside exactly the local connector control.
 assert all(v['strict'] is not None for v in findings[:-1])
 assert findings[-1]['strict'] is None and normal is None
 assert pilot['canonical_edges']==[oid] and pilot['hausdorff_m']<1e-6
 anchor_records=[]
 for sec,idx in [(src['sections'][0],21),(section,6),(section,7)]:
  source_node=sec['edge_steps'][idx][1]
  sid,x,y=db.execute("select id,longitude,latitude from node where source_ref=? and network='rail'",(f'osm:node:{source_node}',)).fetchone()
  fx,fy=f(x,y)
  rx,ry=f(*sec['points'][idx])
  anchor_records.append({'osm_node':source_node,'rs_node':sid,'coordinate_delta_m':math.hypot(rx-fx,ry-fy)})
 assert all(v['coordinate_delta_m']<1e-6 for v in anchor_records[:2])
 assert anchor_records[2]['coordinate_delta_m']>3
 # Test both boundaries by source ID and the direction of each source step, never by distance.
 west=src['sections'][0]['edge_steps'][21:]
 south=steps[:6]
 assert west[0][1]==anchor_records[0]['osm_node'] and south[-1][2]==anchor_records[1]['osm_node']
 assert west[-1][1:]==south[0][1:] and west[-1][0]==south[0][0]
 bridge=west+south[1:]
 assert all(a[2]==b[1] for a,b in zip(bridge,bridge[1:]))
 assert all((v[5]!='yes' or v[4]) and (v[5]!='-1' or not v[4]) for v in bridge)
 sharp=[]
 chain=src['sections'][0]['points'][21:]+section['points'][2:7]
 assert len(chain)==len(bridge)+1
 for i,(a,m,z) in enumerate(zip(chain,chain[1:],chain[2:]),1):
  ax,ay=f(*a);mx,my=f(*m);zx,zy=f(*z)
  norm=math.hypot(mx-ax,my-ay)*math.hypot(zx-mx,zy-my)
  if not norm or ((mx-ax)*(zx-mx)+(my-ay)*(zy-my))/norm<turn:sharp.append(i)
 assert not sharp
 chain_m=transform(f,LineString(chain)).length
 strict=[v['strict'] for v in findings[:-1]]
 totals={'anchor_count':len(bounds)-1,'canonical_edges':sum(len(v['canonical_edges']) for v in strict),
         'meters':sum(v['distance_m'] for v in strict),'max_hausdorff_m':max(v['hausdorff_m'] for v in strict)}
 # Local Xindudong control checks continuation onto the same explicitly adjacent platform-side edge.
 xindudong_id='0d98ff7c-3a33-53f7-9979-991a8c194f91'
 siding=next(v for v in edges if v[0]==xindudong_id)
 assert siding[4]==node[ids[155]] and siding[6] and siding[2]=='siding'
 platform=read(w/'r108-sichuan'/'r108-platforms.json')['EWW'][0]
 assert platform[0]==xindudong_id
 print('totals',totals,'bridge (geometry only)',len(bridge),round(chain_m),anchor_records,flush=True)

 result={'version':'china-osm-202609-v3','source_run':src['run'],'assessment':'planned topology source reference; not actual dispatch',
         'candidate_exit_anchors':findings,'xindudong_isolated_class_pilot':{'baseline':normal,'diagnostic_only':pilot},
         'proven_attach_id':node[ids[6]],'proven_attach_osm_node':ids[6],
         'coordinate_comparison':anchor_records,'strict_south_totals':totals,
         'staged_geometry_only':{'source_pairs':bridge,'meters':chain_m,'explicit_oneway_pairs':sum(t[5] in ('yes','-1') for t in bridge),'missing': ['independent operational direction evidence','versioned map overlay','full individual train replay']},
         'xindudong_platform_candidate':platform}
 with ro(base/'research'/'research.sqlite') as tr:
  result['formal_readback']=tr.execute("select day,count(*),count(corridor) from run where day in ('2026-12-03','2026-12-18') and record='dated_plan' group by day").fetchall()
 import sys
 if '--save' in sys.argv:(here/'R196-dyw-exit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
