import json,pathlib,sys,math,collections
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf8').split('plans={}')[0])
from frontier_exact import row
from inventory import rail_rows,from_wkb
from shapely.geometry import Point
out={}
with opened(BASE) as b,opened(CAN) as g:
 gs,_=sources(g)
 cases=[('HNS','ca0b4f5b-884a-57e9-9328-fc63de3e33a6',.8431214461445254),('TJH','03f3621b-e8e0-5531-9bba-0e330077668f',.5051107),
        ('OMH','cb6d276a-144d-5ccf-b343-282b05a8bf17',.5643988)]
 for s,e,f in cases:
  x,y=row(b,'station',s)[3:5]
  qc=gs(e)[1].interpolate(f,normalized=True)
  # source geometry facts only. Keep published station code separate from tag-only matches.
  facts=[]
  w,bottom,right,top=x-.006,y-.006,x+.006,y+.006
  for id,ref,cl,status,raw,geom in g.execute("""select distinct e.id,e.source_ref,e.class,e.status,o.tags,gm.wgs84_wkb
       from spatial s cross join geometry gm on gm.rowid=s.rowid join entity e on e.id=gm.entity_id join source_object o on o.ref=e.source_ref
       where s.max_x>=? and s.max_y>=? and s.min_x<=? and s.min_y<=? and (e.kind in ('rail','station') or e.class in ('platform','stop_position'))""",(w,bottom,right,top)):
   z=json.loads(raw); l=from_wkb(geom);q=l.distance(qc)*111195*math.cos(math.radians(y))
   if q>170:continue
   facts.append(dict(id=id,source=ref,railway=z.get('railway'),public_transport=z.get('public_transport'),name=z.get('name'),layer=z.get('layer'),role=z.get('service'),ref=z.get('ref'),class0=cl,status=status,dist=round(q,2),on_anchor=id==e))
  facts.sort(key=lambda r:r['dist'])
  # Some stop_position nodes are not standalone entities. Use raw source point joins.
  positions=[]
  for nid,ref,xx,yy,raw in g.execute("""select n.id,n.source_ref,n.longitude,n.latitude,o.tags from node n join source_object o on o.ref=n.source_ref
      where n.longitude between ? and ? and n.latitude between ? and ?
      and (json_extract(o.tags,'$.public_transport')='stop_position' or json_extract(o.tags,'$.railway') in ('stop','station','halt'))""",(w,right,bottom,top)):
   attach=g.execute("select id from edge where from_node=? or to_node=?", (nid,nid)).fetchall()
   rel=g.execute("select m.relation_ref,m.role from source_relation_member m join source_object o on o.ref=m.relation_ref where m.member_ref=? and json_extract(o.tags,'$.public_transport')='stop_area'",(ref,)).fetchall()
   positions.append(dict(node=nid,ref=ref,coordinates=[xx,yy],tags=json.loads(raw),incident=attach,relations=rel))
  out[s]=dict(center=[x,y],anchor=[e,f],details=facts,source_stop_positions=positions)
  print(s,'asset summary',collections.Counter(v['railway'] for v in facts),'closest',[(a['source'],a['role'],a['railway'],a['dist']) for a in facts[:10]],'stop nodes',len(positions),flush=True)
 (P/'R189-three-stations-source-field.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
