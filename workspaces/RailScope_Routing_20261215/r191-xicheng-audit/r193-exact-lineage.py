import collections, functools, json, sqlite3
from pathlib import Path
import sys
w=Path(__file__).resolve().parent.parent if globals().get('__file__','') not in ('','<stdin>') else Path.cwd()
base=w.parent.parent/'data'/'processed'/'railscope-next'
def ro(p): return sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
def replay_prefix(rows):
 # A vertex shared in geometry is not permission to change edge mid-span.
 states=[]
 for j,row in enumerate(rows):
  candidates=[v for v in row[5] if v[4] and v[3]=='operating' and v[2] in {'high_speed','siding','crossover','yard'}]
  if j:
   candidates=[v for v in candidates if any((u[0]==v[0] and v[5]==u[5]+1) or (u[0]!=v[0] and u[5]+1==u[6] and v[5]==0) for u in states)]
  if not candidates:return j
  states=candidates
 return len(rows)

def cv(id,pos,span):return (id,1,'high_speed','operating',True,pos,span)
def frow(*c):return [None]*5+[c]
assert replay_prefix([frow(cv('a',0,2)),frow(cv('b',0,1))])==1
assert replay_prefix([frow(cv('a',0,2)),frow(cv('a',1,2)),frow(cv('b',0,1))])==3

with ro(base/'packs'/'china-osm-202609-v3'/'canonical.sqlite') as c:
 r=json.loads((w/'r108-sichuan'/'dyw-g2803-exact.json').read_text(encoding='utf8'))['sections'][0]
 coords=r['points']; segs=r['edge_steps']
 area=(max(q[0] for q in coords)+.006,min(q[0] for q in coords)-.006,max(q[1] for q in coords)+.006,min(q[1] for q in coords)-.006)
 assert len(coords)==len(segs)+1 and all(a[2]==b[1] for a,b in zip(segs,segs[1:]))
 assert all((st[5]!='yes' or st[4]) and (st[5]!='-1' or not st[4]) for st in segs)
 pairs={(a,z) for _,a,z,*_ in segs}; wanted=pairs|{(z,a) for a,z in pairs}
 edges=c.execute("""select ed.id,e.class,e.status,e.source_ref,ed.forward,ed.reverse,a.source_ref,b.source_ref
 from spatial sp cross join geometry geo on geo.rowid=sp.rowid join entity e on e.id=geo.entity_id
 join edge ed on ed.id=e.id join node a on a.id=ed.from_node join node b on b.id=ed.to_node
 where sp.min_x<=? and sp.max_x>=? and sp.min_y<=? and sp.max_y>=? and e.kind='rail'""",area).fetchall()
 @functools.lru_cache(None)
 def raw(i):
  v=c.execute('select node_ids from source_way where osm_id=?',(i,)).fetchone()
  return json.loads(v[0]) if v else []
 @functools.lru_cache(None)
 def classification(i):
  ref='osm:way:'+str(i)
  return c.execute('select distinct class,status from entity where source_ref=? and kind=\'rail\'',(ref,)).fetchall()
 ix=collections.defaultdict(list)
 for eid,cl,status,ref,f,rvs,aref,zref in edges:
  if not(ref.startswith('osm:way:') and aref.startswith('osm:node:') and zref.startswith('osm:node:')): continue
  oid,a,z=(int(x.rsplit(':',1)[1]) for x in (ref,aref,zref))
  ids=raw(oid)
  if ids.count(a)!=1 or ids.count(z)!=1:continue
  lo,hi=ids.index(a),ids.index(z)
  span=ids[lo:hi+1] if lo<=hi else list(reversed(ids[hi:lo+1]))
  for j,(s,t) in enumerate(zip(span,span[1:])):
   if (s,t) in wanted: ix[s,t].append((eid,oid,cl,status,bool(f),j,len(span)-1))
   if (t,s) in wanted: ix[t,s].append((eid,oid,cl,status,bool(rvs),len(span)-2-j,len(span)-1))
 counts=collections.Counter();rows=[]; byway=collections.defaultdict(list)
 classes={'high_speed','siding','crossover','yard'}
 for j,(way,a,z,*_) in enumerate(segs):
  vals=ix[a,z]
  if any(v[4] and v[3]=='operating' and v[2] in classes for v in vals): st='strict_pair'
  elif any(v[3]=='operating' and v[2] in classes for v in vals): st='direction_only'
  elif vals: st='classification_or_status'
  elif raw(way): st='raw_way_present_pair_not_mapped'
  else:st='raw_way_absent_no_pair'
  row=[j,way,a,z,st,vals]
  counts[st]+=1
  byway[way].append(st)
  rows.append(row)
 prefix=replay_prefix(rows)
 nodes=[v[1] for v in segs]+[segs[-1][2]]
 refs=[f'osm:node:{n}' for n in nodes]
 sq=','.join('?' for n in nodes)
 present=dict(c.execute(f"select source_ref,id from node where source_ref in ({sq}) and network='rail'",refs))
 raw_nodes={n for n, in c.execute(f"select osm_id from source_node where osm_id in ({sq})",nodes)}
 boundaries=[(j,n,present.get(refs[j]),coords[j]) for j,n in enumerate(nodes) if n in raw_nodes or refs[j] in present]
 seam=present.get(refs[prefix]) if prefix<len(rows) else None
 neighbors=c.execute("""select ed.id,e.source_ref,e.class,e.status,ed.from_node,ed.to_node,ed.forward,ed.reverse,ed.meters
 from edge ed join entity e on e.id=ed.id where ed.from_node=? or ed.to_node=?""",(seam,seam)).fetchall() if seam else []
 with ro(base/'research'/'research.sqlite') as db:
  counts_db=db.execute("select day,count(*),count(corridor) from run where day in ('2026-12-03','2026-12-18') and record='dated_plan' group by day").fetchall()
 out={'counts':dict(counts),'formal_readback':counts_db,'canonical_candidates':len(edges),'by_way':{str(k):dict(collections.Counter(v)) for k,v in byway.items()},'steps':rows,'strict_prefix_steps':prefix,'seam_node':seam,'seam_edges':neighbors,'shared_boundaries':boundaries}
 out['source_steps_with_explicit_oneway']=sum(t[5] in ('yes','-1') for t in segs)
 print(json.dumps({k:v for k,v in out.items() if k not in ('steps','by_way','shared_boundaries')},ensure_ascii=False))
 for row in rows:
  if row[4]!='strict_pair' and (row[0]<25 or row[0]>230 or row[4] not in ['raw_way_absent_no_pair','raw_way_present_pair_not_mapped']):print(row)
 if '--save' in sys.argv:
  (w/'r191-xicheng-audit'/'R193-exact-lineage.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
