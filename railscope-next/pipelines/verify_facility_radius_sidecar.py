import collections,hashlib,json,pathlib,re,sqlite3,sys
from build_facility_radius_sidecar import raw,non_rail_surface,urb,OFFSETS,sha
p,base,canon=map(pathlib.Path,sys.argv[1:])
c,old,g=[sqlite3.connect(x.resolve().as_uri()+'?mode=ro',uri=True) for x in (p,base,canon)]
meta=dict(c.execute('select * from metadata'))
for k,v in old.execute('select * from metadata'):assert meta[k]==v
summary=json.loads(meta['facility_radius_counts'])
assert c.execute('pragma integrity_check').fetchone()==('ok',)
assert sha(p)==json.loads(p.with_suffix('.proof.json').read_bytes())['output_sha256']
assert sha(base)==meta['facility_radius_base_sha256']
for (n,) in old.execute("select name from sqlite_schema where type='table' and name!='metadata'"):
 assert re.fullmatch(r'\w+',n)
 assert old.execute(f'select * from {n} order by 1').fetchall()==c.execute(f'select * from {n} order by 1').fetchall(),n
assert c.execute("select count(*) from facility_radius_candidate where distance_m<0 or distance_m>radius_m+1e-6 or facility_type in ('metro_station','dep_metro')").fetchone()==(0,)
for table in ('facility_radius_candidate','facility_polygon_support'):
 cnt=collections.Counter(n for n, in c.execute('select node_id from '+table))
 k='radius' if 'radius' in table else 'polygon'
 assert (len(cnt),sum(x==1 for x in cnt.values()),sum(x>1 for x in cnt.values()),sum(cnt.values()))==tuple(summary[k][m] for m in ('nodes','single','overlap','pairs'))
 for pid,name in c.execute('select distinct place_id,name from '+table):
  t=g.execute('select tags from entity e join source_object s on s.ref=e.source_ref where e.id=?',(pid,)).fetchone()
  assert t and not non_rail_surface(name,raw(t[0])) and not urb(raw(t[0])),(pid,name)
for name,raw_nodes in OFFSETS.items():
 for osm in raw_nodes:
  n=g.execute("select id from node where source_ref=? and network='rail'",(f'osm:node:{osm}',)).fetchone()[0]
  v=c.execute('select place_id,name,facility_type from facility_radius_candidate where node_id=? order by name',(n,)).fetchall()
  assert sum(z[1]==name and z[2]=='line_office' for z in v)==1,(name,n,v)
assert c.execute("select count(*) from facility_radius_candidate where name in ('曲阜高铁汽车站','机场巴士','北京站东街场站')").fetchone()==(0,)
print('PASS: SQLite integrity, release preimage hash and all prior tables; national-only candidate types, distances, alias dedup, Qufu 8+2+2 exact nodes, independent reach/readback.')
