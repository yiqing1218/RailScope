"""Use the same G6567 physical alignment for different stopping patterns without copying track geometry."""
import collections,functools,itertools,json,math,re,runpy
from pathlib import Path
P=Path(__file__).resolve().parent;g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,contact,travel,canon,ARCHIVES,scan
from throat import xy_of
from shapely.geometry import Point
b=g['opened'](g['BASE']);m=g['opened'](g['CAN']);c=g['Scoped'](m,b,())
gs,_=sources(m)
doc=json.loads((P/'R205-g6567-exact-national-stops.json').read_text('utf8'))
assert doc['summary']['graph']==g['graph_sig']()
dates=('2026-12-03','2026-12-18')
R=[x for x in b.execute("select id,day,code,source,corridor from run where record='dated_plan' and day in (?,?) and code in ('G6553','G6549','G6555')",dates) if x[4] is None]
S=collections.defaultdict(set)
for r,d,code,s,_ in R:S[s].add(r.rsplit(':',1)[1])
A={s:scan(*ARCHIVES[s],ids) for s,ids in S.items() if s in ARCHIVES}
@functools.lru_cache(None)
def point_candidates(st,e,a,z):
 x,y=xy_of(b,st); src,L=gs(e)
 p=L.interpolate(a,normalized=True);q=L.interpolate(z,normalized=True)
 sx=111195*math.cos(math.radians(y))
 d=Point(x,y).distance(L)*min(sx,111195)
 if d>850:return ()
 station=g['one'](b,'select name from station where id=?',(st,))[0]
 out={}
 if src.startswith('osm:way:'):
  v=g['one'](m,'select node_ids from source_way where osm_id=?',(int(src.rsplit(':',1)[1]),))
  if v:
   for nid,xx,yy,t in m.execute("""select osm_id,longitude,latitude,tags from json_each(?) j
           cross join source_node n on n.osm_id=j.value
          where json_extract(tags,'$.railway')='stop' AND json_extract(tags,'$.public_transport')='stop_position'
          AND json_extract(tags,'$.train')='yes' AND coalesce(json_extract(tags,'$.subway'),'')<>'yes'""",v):
    tag=json.loads(t);name=tag.get('name:zh') or tag.get('name') or ''
    if name.rstrip('站')!=station.rstrip('站'):continue
    t=Point(xx,yy);f=L.project(t,normalized=True)
    if L.distance(t)<1e-8 and min(a,z)+1e-8<f<max(a,z)-1e-8:
     out[round(f,12)]=[f,'osm:node:'+str(nid)]
 for n in range(1,20):
  f=a+(z-a)*n/20;p=L.interpolate(f,normalized=True)
  if math.hypot((p.x-x)*sx,(p.y-y)*111195)>650:continue
  w=contact(m,gs,st,e,f)['positive']
  if w and round(f,12) not in out:out[round(f,12)]=[f,w[0]]
 return tuple(out.values())
def trim(L,lo,hi):
 a,u=lo;z,v=hi
 if (a==z and abs(u-v)<1e-8) or a>z:return ()
 result=[]
 for k,(e,d,f,t) in enumerate(L[a:z+1],a):
  f=u if k==a else f;t=v if k==z else t
  if abs(f-t)>1e-8:result.append((e,d,f,t))
 return tuple(result)
def variant(calls,p):
 base=['GGQ','XWQ','DAQ','IOQ','XJA']
 orig=[tuple(tuple(x) for x in L) for L in p['paths']]
 flat=tuple(itertools.chain.from_iterable(orig))
 for e,*_ in flat:c.edge(e)
 if not c.search.validate(orig):return []
 k=0;poses={}
 for i,s in enumerate(base[:-1]):
  poses[s]=[(k,flat[k][2],p['contacts'][i])];k+=len(orig[i])
 poses[base[-1]]=[(len(flat)-1,flat[-1][3],p['contacts'][-1])]
 for s in [v[1] for v in calls if v[1] not in poses]:
  poses[s]=[(i,f,proof) for i,(e,d,a,z) in enumerate(flat) for f,proof in point_candidates(s,e,a,z)]
 if any(not poses[u[1]] for u in calls):
  return [],[v[1] for v in calls if not poses[v[1]]]
 out=[]
 for loc in itertools.islice(itertools.product(*(poses[v[1]] for v in calls)),3000):
  paths=[];times=[]
  for i,(a,z) in enumerate(itertools.pairwise(loc)):
   L=trim(flat,a[:2],z[:2]);t=travel(c,L,calls[i][2]) if L else 0
   if not 0<t<=calls[i+1][3]-calls[i][4]:break
   paths.append(L);times.append(t)
  else:
   if c.search.validate(paths):
    out.append(dict(paths=paths,seconds=times,proof=[v[2] for v in loc]))
 return out,[]
rows=[]
for r,d,code,s,_ in R:
 ss=g['calls'](b,r);key=r.rsplit(':',1)[1];meta,active,st=A[s]
 assert (d.replace('-',''),meta[key]) in active and sorted(st[key])==[(v[0]+1,v[1],v[3],v[4]) for v in ss]
 out={};missing=set()
 for p in doc['candidates']:
  vals,fail=variant(ss,p)
  missing.update(fail)
  for c0 in vals:out[tuple(canon(t) for t in c0['paths'])]=c0
 rows.append(dict(run=r,date=d,code=code,unique_dated_schedules=len(out),missing_station_contacts=sorted(missing),examples=list(out.values())[:2]))
 print(d,code,'strict whole matches',len(out),'missing contacts',sorted(missing),flush=True)
with (P/'R205-guangshen-shared-alignment-different-stops.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(graph=g['graph_sig'](),rows=rows,formal_writes=0))+'\n')
