"""Reanchor extra Dongguan stops at literal source nodes, and reuse surrounding sections unchanged."""
import collections,functools,itertools,json,math,runpy
from pathlib import Path
from shapely.geometry import Point
P=Path(__file__).resolve().parent;g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,travel,canon,ARCHIVES,scan
from throat import load_region
from directed_port_witnesses import directed_port_witnesses as follow
b=g['opened'](g['BASE']);m=g['opened'](g['CAN']);c=g['Scoped'](m,b,())
load_region(c,(113.54,22.901,114.075,23.20));gs,_=sources(m)
K={}
source=collections.defaultdict(list)
for e,v in c.graph.edges.items():
 src,geom=gs(e)
 if not src.startswith('osm:way:'):continue
 rt=g['one'](m,'select tags from source_object where ref=?',(src,))
 if not rt:continue
 t=json.loads(rt[0])
 if t.get('railway')!='rail' or t.get('railway:traffic_mode')=='freight' or t.get('usage')=='freight' or t.get('passenger')=='no' or t.get('service') in ('yard','spur') or t.get('access') in ('no','private'):
  continue
 K[e]=v
 if any(abs(geom.bounds[i]-a)<.023 for i,a in ((0,113.85442),(2,113.85442))) and geom.distance(Point(113.85442,23.091229))<.02:
  source[int(src.rsplit(':',1)[1])].append((e,geom))
ports={}
for way,es in source.items():
 v=g['one'](m,'select node_ids from source_way where osm_id=?',(way,))
 if not v:continue
 for raw,x,y in m.execute("""select osm_id,longitude,latitude from json_each(?) j cross join source_node n on n.osm_id=j.value
   where json_extract(tags,'$.railway')='stop' AND json_extract(tags,'$.public_transport')='stop_position'
   AND json_extract(tags,'$.train')='yes' AND coalesce(json_extract(tags,'$.subway'),'')<>'yes'
   AND json_extract(tags,'$.name')='东莞'""",v):
  Q=Point(x,y)
  for e,geom in es:
   f=geom.project(Q,normalized=True)
   if geom.distance(Q)<1e-8 and 1e-8<f<1-1e-8:
    for d in (True,False):
     if K[e][4 if d else 5]:ports[(e,d,f)]=dict(raw_node=raw,source_way=way,position=[x,y])
doc=json.loads((P/'R205-guangshen-shared-alignment-different-stops.json').read_text('utf8'))
assert doc['graph']==g['graph_sig']()
don={q['date']:q for q in doc['rows'] if q['code']=='G6553'}
RT=[t for t in b.execute("select id,day,code,source from run where day in ('2026-12-03','2026-12-18') and code in ('G6549','G6555') and record='dated_plan' and corridor is null")]
by=collections.defaultdict(set)
for r,d,code,s in RT:by[s].add(r.rsplit(':',1)[1])
ar={s:scan(*ARCHIVES[s],t) for s,t in by.items()}
@functools.lru_cache(None)
def reach(a,Z):
 return follow(K,c.graph.adjacency,c.search.turn,a,Z)[0]
rpt=[]
for r,d,code,s in RT:
 ss=g['calls'](b,r);call=[k[1] for k in ss]
 donor=don[d];dd=g['calls'](b,donor['run'])
 assert call[:2]==['GGQ','XWQ'] and call[2]=='RTQ' and call[:2]+call[3:]==[v[1] for v in dd]
 trip=r.rsplit(':',1)[1];a0,cal,raw=ar[s]
 assert (d.replace('-',''),a0[trip]) in cal and sorted(raw[trip])==[(v[0]+1,v[1],v[3],v[4]) for v in ss]
 candidates={}; fail=collections.Counter()
 for ex in donor['examples']:
  old=[tuple(tuple(q) for q in x) for x in ex['paths']]
  for x in old:
   for e,*_ in x:c.edge(e)
  P0=old[1][0][:3];Z=(*old[1][-1][:2],old[1][-1][3])
  base_length=sum(c.graph.edges[e][2]*abs(y-x) for e,_,x,y in old[1])
  for P1, (l,u) in reach(P0,tuple(ports)).items():
   W=reach(P1,(Z,))
   if Z not in W:fail['no_exit']+=1;continue
   n,v=W[Z]
   if l+n>1.12*base_length+1000:fail['route_delta']+=1;continue
   put=old[:1]+[u,v]+old[2:]
   if not c.search.validate(put):fail['whole_topology']+=1;continue
   lower=[travel(c,path,code) for path in put]
   if not all(0<t<=y[3]-x[4] for t,(x,y) in zip(lower,itertools.pairwise(ss))):fail['clock']+=1;continue
   pids=ex['proof'][:2]+[ports[P1]]+ex['proof'][2:]
   candidates[tuple(canon(t) for t in put)]=dict(paths=put,times=lower,passenger_proof=pids,donor=donor['run'])
 rpt.append(dict(run=r,code=code,day=d,candidates=len(candidates),rejected=dict(fail),examples=list(candidates.values())[:2]))
 print(d,code,'whole directed fits',len(candidates),'rejected',dict(fail),flush=True)
with (P/'R205-dongguan-named-stops-splice.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(graph=g['graph_sig'](),formal_writes=0,ports=[(p,v) for p,v in ports.items()],rows=rpt))+'\n')
print('exact Dongguan directed ports',len(ports),flush=True)
