"""Check public OSM node and dated Way evidence for the R196 isolation fixture."""
import collections, hashlib, json, math, sqlite3
from datetime import datetime
from pathlib import Path
import sys
from shapely.geometry import Point, Polygon, LineString
from shapely.ops import transform

here=Path(__file__).resolve().parent if __file__!='<stdin>' else Path.cwd()
w=here.parent
root=w.parents[1]
def load(p):return json.loads(Path(p).read_text('utf-8-sig'))
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def public(part):
 return here/f'R196-osm-{part}.json'
files=[public(p) for p in ('ways','nodes','relation','platform-1573958552','platform-1191352612')]
def entities(path,ty):
 return {v['id']:v for v in load(path)['elements'] if v['type']==ty}
ways,nodes,rels=[entities(p,k) for p,k in zip(files,('way','node','relation'))]
r=rels[1925853]
rels_members=collections.defaultdict(set)
for m in r['members']:
 if m['type']=='way':rels_members[m['ref']].add(m['role'])
source=load(here/'R196-dyw-exit.json')
bridge=source['staged_geometry_only']['source_pairs']
snapshot=load(w/'r108-sichuan'/'dyw-g2803-exact.json')
gtfs_dates=['2026-12-03','2026-12-18']
def xy(n):return (nodes[n]['lon'],nodes[n]['lat'])
def plain(tr):
 return {key:tr.get(key) for key in ('id','version','timestamp')}
def dated(obj,day):
 # Before China Standard Time midnight of the earliest operating date.
 return datetime.fromisoformat(obj['timestamp'].replace('Z','+00:00'))<datetime.fromisoformat(day+'T00:00:00+08:00')
assert all(dated(e,gtfs_dates[0]) for e in [*ways.values(),*nodes.values(),r])
tally=collections.Counter()
per_segment=[]
for oid,a,b,_,positive,existing_tag,*_ in bridge:
 v=ways[oid]; tags=v.get('tags',{})
 assert tags.get('railway')=='rail' and tags.get('gauge') in ('1435',None)
 assert a in nodes and b in nodes
 u,z=(a,b) if positive else (b,a)
 assert (u,z) in zip(v['nodes'],v['nodes'][1:])
 assert tags.get('oneway','')==existing_tag
 assert existing_tag not in ('yes','-1') or (positive if existing_tag=='yes' else not positive)
 own='xicheng_main' if oid in rels_members and tags.get('ref')=='3040' and tags.get('usage')=='main' else tags.get('service')
 assert own in ('xicheng_main','crossover','siding')
 tally[own]+=1
 if tags.get('passenger_lines')=='2':tally['two_passenger_tracks_one_geometry']+=1
 roles=sorted(rels_members.get(oid,set()))
 if roles in ([],['']) and not any(k in tags for k in ('oneway','railway:preferred_direction','railway:signal:direction')):
  tally['no_explicit_operational_direction']+=1
 per_segment.append({'way':plain(v),'node_ids':[a,b],'from':xy(a),'to':xy(b),'kind':own})
assert tally['no_explicit_operational_direction']==len(bridge)
pp=snapshot['stops'][0]
assert pp['platform']==1573958552 and pp['way']==1573958563
x0,y0=pp['clip_point']
f=lambda x,y,z=None:((x-x0)*111195*math.cos(math.radians(y0)),(y-y0)*111195)
A,Z=pp['clip_nodes']
assert any(oid==pp['way'] and {a,b}=={A,Z} for oid,a,b,*_ in bridge)
clip=transform(f,LineString([xy(A),xy(Z)]))
p=Point(0,0); clipping_error=p.distance(clip)
assert clipping_error<.05
pn=entities(files[3],'node')
platform=entities(files[3],'way')[pp['platform']]
assert platform.get('tags',{}).get('railway')=='platform'
assert all(dated(q,gtfs_dates[0]) for q in [platform,*pn.values()])
pl_coords=[(pn[q]['lon'],pn[q]['lat']) for q in platform['nodes']]
is_area=len(pl_coords)>=4 and pl_coords[0]==pl_coords[-1]
pg=transform(f,(Polygon if is_area else LineString)(pl_coords))
assert pg.is_valid and not pg.contains(p)
diag=[]
anchor=clip.project(p)
for d in (-7,0,7):
 q=clip.interpolate(anchor+d)
 sep=q.distance(pg)
 assert .55<sep<18
 diag.append(round(sep,3))
version_ref={
 'canonical_manifest_sha256':digest(root/'data'/'processed'/'railscope-next'/'packs'/'china-osm-202609-v3'/'manifest.json'),
 'source_files':{p.name:digest(p) for p in files},
 'published_osm_edit_cap_way':max(v['timestamp'] for v in ways.values()),
 'published_osm_edit_cap_node':max(v['timestamp'] for v in nodes.values()),
 'relation':plain(r),
}
focus={
 'north_incoming':{'6b209021-a139-5f6d-baa5-3d20b9de6ebe'},
 'south_join_existing_next':{'cf4a4802-f598-5674-82fe-cd05848f889f'},
 'south_join_existing_arrival':{'5003bcfa-6eec-5fe3-8340-1a2d17c130a0'},
 'south_join_existing_unknown':{'0487628b-57f3-5a0e-b914-ba7ef37df5fc'},
 'existing_new_xindudong_class_pilot':{'d0178aa6-9be4-5ff6-bf11-f642bc73f809'},
 'retained_south_44':{e for v in source['candidate_exit_anchors'] if v['strict'] for e in v['strict']['canonical_edges']},
}
assert len(focus['retained_south_44'])==44
corridors=collections.defaultdict(set)
legs=collections.Counter()
with sqlite3.connect((root/'data'/'processed'/'railscope-next'/'research'/'research.sqlite').as_uri()+'?mode=ro',uri=True) as db:
 for cid,s in db.execute('select id,edges from corridor'):
  ids={v[0] for v in json.loads(s)}
  for k,es in focus.items():
   if es&ids:corridors[k].add(cid)
 for lid,s in db.execute('select id,edges from leg'):
  ids={v[0] for v in json.loads(s)}
  for k,es in focus.items():
   if es&ids:legs[k]+=1
 guard={}
 for k,edge_ids in focus.items():
  sub=sorted(corridors[k]); rows=[]
  for i in range(0,len(sub),300):
   cids=sub[i:i+300]
   rows.extend(db.execute("select day,count(*) from run where record='dated_plan' and corridor in ("+','.join('?' for _ in cids)+") group by day",cids))
  days=collections.Counter()
  for d,n in rows:days[d]+=n
  guard[k]={'edge_ids':sorted(edge_ids),'corridor_count':len(sub),'leg_count':legs[k], 'dated_total':sum(days.values()),'focus_dated':{d:days[d] for d in gtfs_dates}}
 print('guard', {k:{n:v for n,v in x.items() if n!='edge_ids'} for k,x in guard.items()},flush=True)
result={
 'schema':'railscope.review-evidence-only/1','run':snapshot['run'],
 'boundary_pair':source['coordinate_comparison'][:2],
 'sources':version_ref,'rails_in_order':per_segment,
 'counts':dict(tally),'raw_rail_way_count':len({v[0] for v in bridge}),
 'dated_plan_checks_not_track_assignments':gtfs_dates,
 'preserve_existing_research_references':guard,
 'station_face':{'platform':plain(platform),'siding_way':plain(ways[pp['way']]),'source_edge_clip_osm_node_ids':[A,Z],
                 'shape':'area' if is_area else 'linear platform feature', 'stop_off_clip_m':clipping_error,'platform_distances_m':diag},
 'not_publishable':['OSM paired carriageway geometry is not track-level direction evidence',
                    'dedicated versioned isolated overlay and prior-route reference regression not completed',
                    'no train-specific whole-run replay or formal readback of a new route'],
}
print(json.dumps({k:v for k,v in result.items() if k not in ('rails_in_order','preserve_existing_research_references')},ensure_ascii=False))
if '--save' in sys.argv:
 (here/'R196-validated-source-stage.json').write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
