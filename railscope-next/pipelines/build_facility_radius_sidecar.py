from __future__ import annotations
import argparse,collections,contextlib,gzip,hashlib,json,math,os,pathlib,re,sqlite3,unicodedata
from shapely import wkb
from shapely.geometry import Point
VERSION='facility-national-radius-v2'
OFFSETS={'南夏宋线路所':[5513712106,5513712107,6097239063,6384732099,9577031738,7394817446,7394817447,7394817450],'大王庄线路所':[12501187321,12501187322],'小北山线路所':[12501187332,6384732118]}
URBAN={'metro_station','dep_metro','subway','light_rail','tram','monorail','metro'}
SCHEMA="""
CREATE TABLE facility_radius_candidate(
 node_id TEXT NOT NULL,place_id TEXT NOT NULL,name TEXT NOT NULL,
 facility_type TEXT NOT NULL,distance_m REAL NOT NULL,radius_m REAL NOT NULL,
 PRIMARY KEY(node_id,place_id)) WITHOUT ROWID;
CREATE INDEX facility_radius_by_place ON facility_radius_candidate(place_id,node_id);
CREATE TABLE facility_polygon_support(
 node_id TEXT NOT NULL,place_id TEXT NOT NULL,name TEXT NOT NULL,facility_type TEXT NOT NULL,
 evidence TEXT NOT NULL,PRIMARY KEY(node_id,place_id)) WITHOUT ROWID;
CREATE TABLE facility_site_alias(
 source_place_id TEXT PRIMARY KEY,place_id TEXT NOT NULL,rule TEXT NOT NULL) WITHOUT ROWID;
"""
def js(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def ro(p):return sqlite3.connect(pathlib.Path(p).resolve().as_uri()+'?mode=ro',uri=True,timeout=60)
def sha(p):
 with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def norm(s):return re.sub(r'\s+','',unicodedata.normalize('NFKC',s).casefold()).removesuffix('站')
def raw(s):
 try:return json.loads(s) if s else {}
 except ValueError:return {}
def urb(t):
 ids={str(t.get(x,'')).lower() for x in ('railway','station','construction','proposed')}
 h=' '.join(str(t.get(k,'')) for k in ('name','name:zh','operator','network','operator:zh')).lower()
 return bool(ids&URBAN or any(t.get(x)=='yes' for x in ('subway','monorail','tram','light_rail')) or any(x in h for x in ('地铁','轻轨','有轨电车','磁悬浮','轨道交通','metro','subway','tramway')))
def bus(n,t):
 s=n.lower()
 return (t.get('amenity')=='bus_station' or t.get('highway')=='bus_stop' or t.get('bus')=='yes' and t.get('train')!='yes' or
     any(w in s for w in ('汽车站','汽车客运','机场巴士','公交','巴士站','coach station','bus station','bus terminal')))
def non_rail_surface(name,t):
 n=name.casefold()
 return bool(bus(name,t) or t.get('aerialway') not in (None,'','no') or t.get('cable_car')=='yes' or t.get('ferry')=='yes' or t.get('amenity')=='ferry_terminal' or t.get('railway') in ('funicular','cable_car','aerialway') or any(w in n for w in ('索道','缆车','缆索','吊缆','cable car','funicular','gondola lift')))
def allowed(row,typ):
 if typ in URBAN or row is None:return False,'no_current_named_national_site'
 pid,n,kind,cls,status,src,t,shape=row; t=raw(t)
 if status in ('disused','construction','planned','abandoned','proposed','demolished','closed') or t.get('railway') in ('construction','proposed','disused','abandoned') or urb(t) or non_rail_surface(n,t):return False,'non_national_or_inactive_site'
 if not shape or not n or kind not in ('station','facility'):return False,'no_current_named_national_site'
 if typ=='rail_station' and not (kind=='station' and cls=='rail_station' and (t.get('train')=='yes' or t.get('railway') in ('station','halt','stop'))):return False,'unproved_raw_rail_station'
 if typ in ('line_office','station_area') and kind!='facility':return False,'facility_type_conflict'
 return True,None
def national_edge(kind,cls,status,t):
 d=raw(t)
 return kind=='rail' and cls not in URBAN and not non_rail_surface(str(d.get('name','')),d) and status not in ('disused','construction','planned','abandoned','proposed','demolished','closed') and not urb(d) and d.get('railway') in ('rail','narrow_gauge')
def build(pack,base,circle,summary,polygon,out):
 pack,base,circle,summary,polygon,out=map(pathlib.Path,(pack,base,circle,summary,polygon,out))
 base=base.resolve();out=out.resolve()
 if out.exists() or base==out:raise FileExistsError(out)
 scope0=json.loads((pack/'manifest.json').read_bytes()); scope=scope0['snapshot']+':'+scope0['files']['canonical.sqlite']
 old=ro(base);g=ro(pack/'canonical.sqlite')
 assert old.execute("select value from metadata where key='scope'").fetchone()==(scope,)
 assert old.execute("select count(*) from auto_line_office_endpoint").fetchone()==(615,)
 radii={k:v*1000 for k,v in json.loads(summary.read_bytes())['radii'].items() if k not in URBAN}
 oldsha=sha(base)
 g.execute('CREATE TEMP TABLE needed(id TEXT PRIMARY KEY) WITHOUT ROWID')
 nodes={}
 for l in gzip.open(circle,'rt',encoding='utf8'):
  x=json.loads(l);n=x['node'];assert n not in nodes; nodes[n]=x['members']
 cpairs=sum(len(v) for v in nodes.values());ccounts=collections.Counter()
 for n in nodes:g.execute('INSERT INTO needed VALUES (?)',(n,))
 polys=collections.defaultdict(list)
 for l in gzip.open(polygon,'rt',encoding='utf8'):
  x=json.loads(l)
  if x['decision']!='inside_one_with_track_support':continue
  for a in x['possible_areas']:
   if a['geo']=='inside' and a.get('directed_inside') and a['type'] in radii and not a['inactive']:
    polys[x['node']].append(a)
 g.executemany('INSERT OR IGNORE INTO needed VALUES (?)',((n,) for n in polys))
 roles=collections.defaultdict(set); rows={}; shapes={}; named=collections.defaultdict(list)
 for pid,n,k,c,s,sr,t,b in g.execute("""SELECT e.id,e.name,e.kind,e.class,e.status,e.source_ref,s.tags,gg.wgs84_wkb
 FROM entity e JOIN geometry gg ON e.id=gg.entity_id LEFT JOIN source_object s ON e.source_ref=s.ref WHERE e.kind IN ('station','facility') AND e.name<>''"""):
  rows[pid]=(pid,n,k,c,s,sr,t,b)
 for v in nodes.values():
  for m in v:roles[m['place']].add(m['type'])
 for v in polys.values():
  for m in v:roles[m['id']].add(m['type'])
 # Same-name aliases are considered even if one site marker is not independently hit by the circles.
 for pid,r in rows.items():
  if pid not in roles:
   if r[2:4]==('station','rail_station'):roles[pid].add('rail_station')
   elif r[2]=='facility' and r[3] in ('station_area','junction','signal_box','crossover') and r[1].endswith('线路所'):roles[pid].add('line_office')
 for pid,ts in roles.items():
  rr=rows.get(pid)
  if not rr or not any(allowed(rr,t)[0] for t in ts):continue
  key=norm(rr[1])
  if not key:continue
  z=wkb.loads(rr[-1]);shapes[pid]=z
  if z.is_empty or not z.is_valid:continue
  if ts&{'rail_station','station_area','line_office'}:named[key].append(pid)
 alias={}
 for key,ls in named.items():
  for source in ls:
   a=shapes[source]
   if a.geom_type not in ('Polygon','MultiPolygon'):continue
   family=roles[source]
   hits=[]
   for marker in ls:
    if marker==source:continue
    b=shapes[marker]
    samefamily=('line_office' in family and 'line_office' in roles[marker]) or ('station_area' in family and 'line_office' not in family and 'rail_station' in roles[marker]) or ('rail_station' in family and 'rail_station' in roles[marker])
    if samefamily and b.geom_type=='Point' and a.covers(b):hits.append(marker)
   if len(hits)==1:alias[source]=hits[0]
 incident=collections.defaultdict(set); active_edges=set()
 for end in ('from_node','to_node'):
  for node,edge,ek,ec,st,t in g.execute(f"""SELECT q.id,e.id,en.kind,en.class,en.status,s.tags FROM needed q
   CROSS JOIN edge e ON e.{end}=q.id JOIN entity en ON en.id=e.id LEFT JOIN source_object s ON en.source_ref=s.ref"""):
   if national_edge(ek,ec,st,t):incident[node].add(edge);active_edges.add(edge)
 referenced={a for v in OFFSETS.values() for a in v}; qf={}
 for n,s in g.execute("""SELECT q.id,n.source_ref FROM needed q JOIN node n on q.id=n.id where n.network='rail'"""):
  tail=(s or '').split(':')[-1]
  if tail.isdigit() and int(tail) in referenced:qf[int(tail)]=n
 outrows=[]; names={}; rowmap={}
 for n,ms in nodes.items():
  if len(incident[n])<2:
   ccounts['insufficient_operating_national_edges_pairs']+=len(ms);continue
  cand={}
  for m in ms:
   pid,typ=m['place'],m['type']
   if typ not in radii:
    ccounts['urban_type']+=1;continue
   ok,why=allowed(rows.get(pid),typ)
   if not ok:
    ccounts[why]+=1;continue
   rid=alias.get(pid,pid);d=float(m['km'])*1000;rad=radii[typ]
   if not 0<=d<=rad+1e-6:raise ValueError((n,m))
   rt=typ
   if rid!=pid and typ=='station_area' and 'rail_station' in roles[rid]:rt='rail_station'
   q=(n,rid,rows[rid][1],rt,d,rad)
   e=cand.get(rid)
   if e is not None:ccounts['same_real_site_alias_pair_dedup']+=1
   if e is None or (d,typ)<(e[4],e[3]):cand[rid]=q
  for k,q in sorted(cand.items()):outrows.append(q)
  if n in qf.values():rowmap[n]=list(cand.values())
 polygon_rows={}
 for n,v in polys.items():
  if len(incident[n])<2:continue
  for a in v:
   pid=a['id'];typ=a['type']; p=alias.get(pid,pid)
   if not allowed(rows.get(pid),typ)[0] or len(set(a['inside_edges']) & incident[n])<2:continue
   if p!=pid and typ=='station_area' and 'rail_station' in roles[p]:typ='rail_station'
   polygon_rows[n,p]=(n,p,rows[p][1],typ,js(dict(rule='at_least_two_operating_national_incident_rails_inside_named_area',area_id=pid,source_ref=a['ref'],inside_national_edges=sorted(set(a['inside_edges'])&incident[n]))))
 qresult={}
 for name,raw_nodes in OFFSETS.items():
  qr={k:[(e[1],e[2],e[3],round(e[4],2)) for e in rowmap.get(qf.get(k),())] for k in raw_nodes}
  qresult[name]=dict(expected=len(raw_nodes),target_membership_found=sum(any(e[1]==name for e in v) for v in qr.values()),
                    sole_real_site=sum(len(v)==1 for v in qr.values()),original_osm_node_candidates=qr)
  assert qresult[name]['target_membership_found']==len(raw_nodes),(name,qr)
 c=collections.Counter(r[0] for r in outrows); cp=collections.Counter(r[0] for r in polygon_rows.values())
 all_counts=collections.defaultdict(set)
 for n,p,*_ in outrows:all_counts[n].add(p)
 for n,p,*_ in polygon_rows.values():all_counts[n].add(p)
 proof=dict(version=VERSION,scope=scope,formal_writes=0,input_sha256=dict(circles=sha(circle),base=oldsha,polygon=sha(polygon)),
  source_circle_counts=dict(nodes=len(nodes),pairs=cpairs),exclusions=ccounts,alias_sites=len(alias),
  radius=dict(nodes=len(c),single=sum(i==1 for i in c.values()),overlap=sum(i>1 for i in c.values()),pairs=len(outrows)),
  polygon=dict(nodes=len(cp),single=sum(i==1 for i in cp.values()),overlap=sum(i>1 for i in cp.values()),pairs=len(polygon_rows)),
  combined=dict(nodes=len(all_counts),single=sum(len(v)==1 for v in all_counts.values()),overlap=sum(len(v)>1 for v in all_counts.values())),
  qufu=qresult,semantic='location candidates only, never confers route, turn, track, berth, or operating authority')
 tmp=out.with_name(out.name+'.tmp')
 if tmp.exists():raise FileExistsError(tmp)
 with contextlib.closing(sqlite3.connect(tmp)) as dest:
  old.backup(dest);dest.executescript(SCHEMA)
  dest.executemany('INSERT INTO facility_radius_candidate VALUES(?,?,?,?,?,?)',sorted(outrows))
  dest.executemany('INSERT INTO facility_polygon_support VALUES(?,?,?,?,?)',sorted(polygon_rows.values()))
  dest.executemany('INSERT INTO facility_site_alias VALUES(?,?,?)',((s,p,'unique_same_normalized_name_and_site_family_marker_contained_by_geometry') for s,p in sorted(alias.items())))
  dest.executemany('INSERT INTO metadata VALUES(?,?)',{'facility_radius_policy':VERSION,'facility_radius_base_sha256':oldsha,'facility_radius_counts':js(proof),'facility_radius_scope':scope}.items())
  assert dest.execute('PRAGMA integrity_check').fetchone()==('ok',)
  for (name,) in old.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name<>'metadata' ORDER BY name"):
   assert re.fullmatch(r'\w+',name)
   assert old.execute(f'SELECT * FROM {name} ORDER BY 1').fetchall()==dest.execute(f'SELECT * FROM {name} ORDER BY 1').fetchall(),name
  for row in old.execute('SELECT * FROM metadata'):assert row in dest.execute('SELECT * FROM metadata').fetchall()
  dest.commit()
 assert sha(base)==oldsha
 os.replace(tmp,out)
 proof['output_sha256']=sha(out)
 out.with_suffix('.proof.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf8')
 return proof
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for field in ('pack','base','circle','summary','polygon','output'):p.add_argument(field)
 a=p.parse_args()
 print(json.dumps(build(a.pack,a.base,a.circle,a.summary,a.polygon,a.output),ensure_ascii=False,indent=2))
