from __future__ import annotations
import argparse,collections,hashlib,itertools,json,math,os,pathlib,re,sqlite3,unicodedata
from contextlib import closing
from shapely import wkb
from shapely.geometry import Point
from shapely.strtree import STRtree

POLICY='auto-nearby-line-office-v1'
AUTH='candidate_anchor_only_not_ownership_clearance_or_dispatch'
SCHEMA="""
CREATE TABLE auto_line_office_endpoint(
 place_id TEXT NOT NULL,node_id TEXT NOT NULL,distance_m REAL NOT NULL,evidence TEXT NOT NULL,
 PRIMARY KEY(place_id,node_id)) WITHOUT ROWID;
CREATE UNIQUE INDEX auto_line_office_one_per_node ON auto_line_office_endpoint(node_id);
CREATE TABLE auto_line_office_review(
 node_id TEXT PRIMARY KEY,decision TEXT NOT NULL,detail TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE auto_line_office_manual_correction(
 node_id TEXT PRIMARY KEY,action TEXT NOT NULL CHECK(action IN ('suppress','assign')),
 place_id TEXT,note TEXT NOT NULL,CHECK((action='suppress' AND place_id IS NULL) OR
 (action='assign' AND place_id IS NOT NULL))) WITHOUT ROWID;
"""
GAUGE='all_explicit_gauges_compatible'
INACTIVE=('planned','construction','disused','abandoned','closed','proposed','demolished')
CROSS={'railway_crossing','crossing','level_crossing','buffer_stop','tram_crossing'}
OFFICE_CLASSES=('junction','crossover','spur_junction','signal_box')
OFFICE_CONSTRUCTION_HOLD={'江榕路线路所':'长赣云贵厦武广上行联络工程，湖南省政府2026-11证实仍在建','谭阳洲线路所':'长赣云贵厦武广下行联络工程，湖南省政府2026-11证实仍在建','南湖西线路所':'武汉枢纽直通工程，新边施工中','黑猪河线路所':'津潍高铁工程，尚无运营开通证据','白水塘线路所':'合湛引北海联络工程，尚无运营开通证据'}
def js(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def ro(p):
 c=sqlite3.connect(pathlib.Path(p).resolve().as_uri()+'?mode=ro',uri=True,timeout=60)
 c.execute('PRAGMA query_only=ON')
 return c
def sha(p):
 with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def hav(a,b):
 x,y=map(math.radians,a);u,v=map(math.radians,b)
 s=math.sin((v-y)/2)**2+math.cos(y)*math.cos(v)*math.sin((u-x)/2)**2
 return 12742000*math.asin(math.sqrt(min(1,s)))
def normalize(name):
 return re.sub(r'[^\w\u3400-\u9fff]','',unicodedata.normalize('NFKC',name or '').lower())
def plausible(name):
 n=normalize(name)
 return n.endswith('线路所') and len(n)>3 and not re.fullmatch(r'[\d_]+线路所',n) and n not in {'铁路线路所','未知线路所','无名线路所','某线路所','未命名线路所','参考线路所'}
def catalog(g):
 wh="e.status NOT IN ('planned','construction','disused','abandoned','closed','proposed','demolished')"
 offices=[]
 for pid,n,cls,src,ver,t,blob in g.execute(f"""select e.id,e.name,e.class,e.source_ref,s.source_version,s.tags,m.wgs84_wkb
 from entity e join source_object s on e.source_ref=s.ref join geometry m on e.id=m.entity_id
 where {wh} and e.kind='facility' and e.class in ('junction','crossover','spur_junction','signal_box')
 and e.name like '%线路所' and e.source_ref like 'osm:node:%'"""):
  raw=json.loads(t); p=wkb.loads(blob) if blob else None
  if not (p and p.geom_type=='Point' and plausible(n) and raw.get('railway') in (*OFFICE_CLASSES,'switch') and normalize(raw.get('name:zh') or raw.get('name',''))==normalize(n)):continue
  offices.append(dict(known_construction_hold=OFFICE_CONSTRUCTION_HOLD.get(n),place_id=pid,name=n,source_ref=src,source_version=ver,canonical_class=cls,raw_railway=raw['railway'],point=p))
 offices.sort(key=lambda x:x['place_id'])
 stations=[]
 for pid,n,src,t,blob in g.execute(f"""select e.id,e.name,e.source_ref,s.tags,m.wgs84_wkb from entity e join geometry m on e.id=m.entity_id
 join source_object s on s.ref=e.source_ref where {wh} and e.kind='station' and e.class='rail_station' and e.name<>'' and e.source_ref like 'osm:node:%'"""):
  raw=json.loads(t);p=wkb.loads(blob) if blob else None
  if not p or p.geom_type!='Point' or raw.get('railway') not in ('halt','station','stop') or (raw.get('subway')=='yes' and raw.get('train')!='yes'):continue
  stations.append(dict(place_id=pid,name=n,source_ref=src,point=p))
 polygons=[]
 for pid,n,src,t,blob in g.execute(f"""select e.id,e.name,e.source_ref,s.tags,m.wgs84_wkb from entity e join geometry m on e.id=m.entity_id
 join source_object s on s.ref=e.source_ref where {wh} and e.kind='facility' and e.class in ('station_area','rail_yard_site')
 and e.name<>'' and s.ref not like 'osm:node:%'"""):
  raw=json.loads(t);p=wkb.loads(blob) if blob else None
  if not p or p.geom_type not in ('Polygon','MultiPolygon') or not p.is_valid or raw.get('landuse')!='railway':continue
  polygons.append(dict(place_id=pid,name=n,source_ref=src,point=p,type='office_area' if '线路所' in n else 'named_station_or_rail_yard_area'))
 return offices,stations,polygons
def pretty(row):
 return {k:v for k,v in row.items() if k!='point'}
def index(rows):return STRtree([r['point'] for r in rows])
def near(rows,idx,xy,r):
 x,y=xy
 xx=r/(111100*max(.1,math.cos(math.radians(y))))
 yy=r/110550
 from shapely.geometry import box
 sel=idx.query(box(x-xx,y-yy,x+xx,y+yy))
 ans=[dict(pretty(rows[int(i)]),distance_m=hav(xy,(rows[int(i)]['point'].x,rows[int(i)]['point'].y))) for i in sel]
 return sorted((q for q in ans if q['distance_m']<=r),key=lambda q:(q['distance_m'],q['place_id']))
def decide(nearest,station_hits,areas,old,corr,radius,margin,station_margin):
 if old:return 'existing_verified_or_conflict',None
 if corr and corr.get('action')=='suppress':return 'manual_suppressed',None
 if corr and corr.get('action')=='assign':
  ch=corr.get('selected')
  if ch and ch.get('known_construction_hold'):return 'manual_target_has_construction_hold',None
  return 'manual_assignment_candidate',ch
 if not nearest or nearest[0]['distance_m']>radius:return 'no_named_office_within_radius',None
 picked=nearest[0]
 if picked.get('known_construction_hold'):return 'nearest_office_has_construction_hold',None
 if len(nearest)>1 and nearest[1]['distance_m']-picked['distance_m']<margin:return 'ambiguous_second_office',None
 if any(q['type']!='office_area' or normalize(q['name'])!=normalize(picked['name']) for q in areas):
  return 'inside_conflicting_named_station_yard_or_office_area',None
 if station_hits and station_hits[0]['distance_m'] <= picked['distance_m']+station_margin:return 'nearby_station_conflict',None
 return 'auto_assigned_candidate',picked
def valid_join(n,from_id,to_id,signed,lm):
 if from_id==to_id or len(signed)<2:return False
 if from_id not in lm or to_id not in lm:return False
 x,y=lm[from_id],lm[to_id]
 if set(x)&set(y):return False
 return True
def build(pack,base,top,v4,out,overrides=None,radius=500.,margin=120.,station_r=350.,station_margin=100.):
 pack,base,top,v4,out=map(pathlib.Path,(pack,base,top,v4,out))
 if out.exists():raise FileExistsError(out)
 g,b,t,v=ro(pack/'canonical.sqlite'),ro(base),ro(top),ro(v4)
 man=json.loads((pack/'manifest.json').read_bytes()); scope=man['snapshot']+':'+man['files']['canonical.sqlite']
 assert b.execute("select value from metadata where key='scope'").fetchone()==(scope,)
 assert t.execute("select value from meta where key='scope'").fetchone()==(scope,)
 assert v.execute("select count(*) from transfer_endpoint where scope<>?",(scope,)).fetchone()==(0,)
 base_sha=sha(base)
 offices,stations,areas=catalog(g)
 oi,si,ai=map(index,(offices,stations,areas)); office_by_id={p['place_id']:p for p in offices}
 corr={}
 inherited=[]
 if b.execute("select 1 from sqlite_schema where name='auto_line_office_manual_correction'").fetchone():
  inherited=[dict(node_id=n,action=a,place_id=z,note=note) for n,a,z,note in b.execute('select * from auto_line_office_manual_correction')]
 inputs=inherited if not overrides else json.loads(pathlib.Path(overrides).read_bytes())
 if inputs:
  for item in inputs:
   k=item['node_id']; act=item['action']; place=item.get('place_id')
   if k in corr or act not in ('suppress','assign') or (act=='assign' and place not in office_by_id) or (act=='suppress' and place is not None) or not item.get('note','').strip():raise ValueError(f'invalid or duplicate correction {k}')
   corr[k]=dict(item)
 protected=collections.defaultdict(set)
 for q in ('place_endpoint','signed_endpoint'):
  for node,place in b.execute(f'select node_id,place_id from {q}'):protected[node].add(q+':'+place)
 for n,txt in b.execute('select node_id,candidates from ownership_conflict'):protected[n].add('ownership_conflict:'+txt)
 for a,z,p in v.execute('select entry_node,exit_node,owner_place_id from verified_display_owner'):
  for n in (a,z):protected[n].add('v4_verified_display_owner:'+p)
 lm={i:(normalize(n),) + tuple('ref:'+normalize(k) for k in [r] if k and normalize(k)) + ('source:'+src,) for i,n,src,r in t.execute("select line_id,name,source_ref,raw_route_ref from line_identity where scope_status not like '%hold%'")}
 names={i:n for i,n in t.execute('select line_id,name from line_identity')}
 nodes={n:(src,x,y,kind,deg) for n,src,x,y,kind,deg in t.execute('select * from transfer_node')}
 known=collections.defaultdict(list); rejected=collections.Counter(); counts=collections.Counter()
 def read_witness_rows(path_kind):
  if path_kind=='direct':
   return t.execute("""select d.key,node_id,node_id,from_line,to_line,path_json,node_transition_kind from direct_witness d join gauge_evidence w using(key)
   where w.state=? order by d.key""",(GAUGE,))
  return t.execute("""select d.key,entry_node,exit_node,from_line,to_line,whole_signed_path_json,'verified_connector_window' from connector_window d join gauge_evidence w using(key)
   where w.state=? order by d.key""",(GAUGE,))
 for k in ('direct','connector'):
  for w,a,z,l,r,p,guard in read_witness_rows(k):
   counts['gauge_compatible_'+k]+=1
   if guard=='common_canonical_degree2_or_line_boundary':rejected['degree2_boundary_not_junction']+=1;continue
   signed=json.loads(p)
   if not valid_join(a,l,r,signed,lm):rejected['same_or_unproved_business_line']+=1;continue
   fst=[(n,nodes.get(n)) for n in sorted({a,z})]
   if any(not rec or rec[3] in CROSS or rec[4]<3 for _,rec in fst):rejected['crossing_or_nonbranch_boundary']+=1;continue
   ev=dict(witness_key=w,kind=k,from_line_id=l,to_line_id=r,from_line_name=names[l],to_line_name=names[r],
    entry_node_id=a,exit_node_id=z,signed_path=signed,graph_guard=guard,gauge_guard=GAUGE)
   for n,_ in fst:known[n].append(ev)
   counts['accepted_physical_' + k]+=1
 if set(corr)-known.keys():raise ValueError('manual correction lacks current qualified physical node: '+str(sorted(set(corr)-known.keys())))
 counts['physical_nodes']=len(known); counts['named_office_markers']=len(offices);counts['station_markers_for_conflict']=len(stations);counts['named_rail_areas_for_conflict']=len(areas)
 tmp=out.with_name(out.name+'.building'); tmp.unlink(missing_ok=True); pending=[]; picked_rows=[]; sample={}
 for node,facts in sorted(known.items()):
  src,x,y,kind,deg=nodes[node]; xy=(x,y);pt=Point(x,y)
  N=near(offices,oi,xy,radius+margin)
  S=near(stations,si,xy,station_r)
  A=[pretty(areas[int(i)]) for i in ai.query(pt,predicate='intersects')]
  if node in corr and corr[node]['action']=='assign':
   off=office_by_id[corr[node]['place_id']]; corr[node]['selected']=dict(pretty(off),distance_m=hav(xy,(off['point'].x,off['point'].y)))
  state,P=decide(N,S,A,protected.get(node),corr.get(node),radius,margin,station_margin)
  counts[state]+=1
  facts=sorted(facts,key=lambda x:(x['kind'],x['witness_key']))
  ev=dict(policy=POLICY,authority=AUTH,decision=state,scope=scope,node_id=node,node_source_ref=src,coordinate=[x,y],
   raw_node_kind=kind,physical_degree=deg,radius_m=radius,second_office_margin_m=margin,nearest_offices=N[:3],
   station_conflicts=S[:2],area_conflicts=A,existing_proof=sorted(protected.get(node,[])),witness_count=len(facts),
   witnesses=facts,can_publish_route=False,can_prove_station_or_office_ownership=False)
  if node in corr:ev['manual_correction']=corr[node]
  if P:
   ev['selected_office']=P
   ev['evidence_type']='auto_nearby_line_office' if state=='auto_assigned_candidate' else 'manual_nearby_line_office_candidate'
   ev['distance_m']=round(P['distance_m'],3)
   picked_rows.append((P['place_id'],node,ev['distance_m'],js(ev)))
  if state!='no_named_office_within_radius':pending.append((node,state,js(ev)))
  if len(sample.setdefault(state,[]))<4:sample[state].append({k:ev[k] for k in ('node_id','node_source_ref','coordinate','nearest_offices','station_conflicts','area_conflicts','existing_proof')})
 counts['unique_candidate_offices']=len({x[0] for x in picked_rows})
 try:
  with closing(sqlite3.connect(tmp)) as o:
   b.backup(o)
   for key in ('auto_line_office_endpoint','auto_line_office_review','auto_line_office_manual_correction'):
    o.execute('DROP TABLE IF EXISTS '+key)
   o.execute("DELETE FROM metadata WHERE substr(key,1,17)='auto_line_office_'")
   o.executescript(SCHEMA)
   o.executemany('insert into auto_line_office_endpoint values(?,?,?,?)',picked_rows)
   o.executemany('insert into auto_line_office_review values(?,?,?)',pending)
   o.executemany('insert into auto_line_office_manual_correction values(?,?,?,?)',[(k,x['action'],x.get('place_id'),x['note']) for k,x in sorted(corr.items())])
   o.executemany('insert into metadata values(?,?)',{'auto_line_office_policy':POLICY,'auto_line_office_authority':AUTH,'auto_line_office_base_sha256':base_sha,'auto_line_office_thresholds':js(dict(radius_m=radius,second_office_margin_m=margin,station_radius_m=station_r,station_margin_m=station_margin)),'auto_line_office_diagnostics':js(counts)}.items())
   assert o.execute('pragma integrity_check').fetchone()==('ok',)
   for k in ('place_endpoint','signed_endpoint','ownership_conflict'):
    assert b.execute(f'select * from {k} order by 1,2').fetchall()==o.execute(f'select * from {k} order by 1,2').fetchall()
   assert o.execute('select count(*) from auto_line_office_endpoint').fetchone()==(len(picked_rows),)
   o.commit()
  assert sha(base)==base_sha
  os.replace(tmp,out)
 except BaseException:
  tmp.unlink(missing_ok=True);raise
 summary=dict(scope=scope,policy=POLICY,authority=AUTH,input_hashes=dict(base=base_sha,topology=sha(top),v4=sha(v4)),output_sha256=sha(out),
  counts=dict(counts),rejected_physical=dict(rejected),examples=sample,formal_writes=0,
  audit_limit='Only current national mesh known directed transfers, not all real rail nor operational evidence')
 out.with_suffix('.proof.json').write_text(json.dumps(summary,ensure_ascii=False,sort_keys=True,indent=2),encoding='utf8')
 return summary
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for k in ('pack','base','topology','v4','out'):p.add_argument(k,type=pathlib.Path)
 p.add_argument('--overrides',type=pathlib.Path)
 p.add_argument('--radius',type=float,default=500)
 p.add_argument('--margin',type=float,default=120)
 a=p.parse_args()
 if not 0<a.radius<=1000 or not 0<a.margin<=500:raise ValueError('Invalid radius or margin')
 print(json.dumps(build(a.pack,a.base,a.topology,a.v4,a.out,a.overrides,a.radius,a.margin)['counts'],ensure_ascii=False,sort_keys=True))
