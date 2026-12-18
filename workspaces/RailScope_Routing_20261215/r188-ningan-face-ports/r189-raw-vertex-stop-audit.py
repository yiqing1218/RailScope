"""Recover mapped passenger stop vertices retained in source_node, not canonical node."""
import pathlib,json,math,collections
from functools import lru_cache
from shapely.geometry import Point
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
old=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf8').split('plans={}')[0])
from frontier_exact import row
F=[old/'r185-D3141-native',old/'r185-G7585-native',old/'r182-g7503-native',P/'r188-g7594-native']
records=[]
with opened(BASE) as b,opened(CAN) as g:
 gs,_=sources(g)
 @lru_cache(None)
 def asset(st,e):
  sn=row(b,'station',st)[1]
  norm=lambda n:n.removesuffix('站')
  way,geom=gs(e)
  if not way.startswith('osm:way:'):return []
  sql="""select n.osm_id,n.source_version,n.longitude,n.latitude,n.tags,exists(select 1 from source_object a where a.ref='osm:node:'||n.osm_id)
  from source_way w cross join json_each(w.node_ids) ids join source_node n on n.osm_id=ids.value
  where w.osm_id=? and json_extract(n.tags,'$.public_transport')='stop_position'
   and (json_extract(n.tags,'$.railway')='stop' or json_extract(n.tags,'$.train')='yes')"""
  result=[]
  for nid,version,x,y,tags,canonical in g.execute(sql,(int(way.split(':')[-1]),)):
   names=json.loads(tags); label=names.get('name:zh') or names.get('name') or ''
   if not label or norm(label)!=norm(sn):continue
   p=Point(x,y)
   err=geom.distance(p)*111195
   if err>=.03:continue
   f=geom.project(p,normalized=True)
   result.append(dict(raw_stop=nid,source_version=version,source_way=way,edge=e,fraction=f,xy=[x,y],geometry_error_m=err,
       exposed_as_source_object=bool(canonical),independently_proves_platform=False))
  return result
 for f in F:
  for h in json.loads((f/'remaining-ui-rows.json').read_text('utf8')):
   for u in h['unresolved']:
    groups={}
    for q in u.get('facts',[]):
     e=q['edge']
     groups[e]=asset(u['station'],e)
    hits=[v for xs in groups.values() for v in xs]
    if hits:records.append(dict(run=h['id'],day=h['day'],code=h['code'],station=u['station'],seq=u['seq'],rows=u['rows'],mapped_anchors=hits))
   print(h['day'],h['code'],len(h['unresolved']),[(r['station'],[q['raw_stop'] for q in r['mapped_anchors']]) for r in records if r['run']==h['id']],flush=True)
 out=dict(graph=graph_sig(),records=records,edges_checked=asset.cache_info().misses,ride_class='map-only; not proof of operational platform')
 (P/'R189-raw-vertex-stop-audit.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
 print('distinct edges checked',out['edges_checked'],'dated mapped matches',len(records))
