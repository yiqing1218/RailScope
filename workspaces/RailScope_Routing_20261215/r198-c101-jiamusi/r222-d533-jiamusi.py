"""Probe D533 second, far-away diamond independently; zero formal writes."""
import itertools, json,runpy
from pathlib import Path
P=Path(__file__).resolve().parent;g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,track
from throat import Budget,Port,load_region
with g['opened'](g['BASE']) as b,g['opened'](g['CAN']) as c:
 gs,_=sources(c);q=g['Scoped'](c,b,())
 a,b0,lon,lat=c.execute("select id,source_ref,longitude,latitude from node where source_ref='osm:node:9922606259'").fetchone()
 load_region(q,(lon-.18,lat-.12,lon+.18,lat+.12))
 run='GTFS:20261203:020000D53305'
 ids=b.execute("select l.edges from (select distinct start,end,leg from quarantine_crossing_motion_v1 where run=? and stationary=0 order by start,end,leg) m join leg l on l.id=m.leg",[run]).fetchall()
 L=[tuple(tuple(z) for z in json.loads(row[0]) if abs(z[2]-z[3])>1e-7) for row in ids];p=L[1]
 f=next(i for i,k in enumerate(p) if k[0]=='9e7b22b1-5949-5501-9535-4f233cf8312d')
 def pt(x):
  return tuple(gs(x.edge)[1].interpolate(x.fraction,normalized=True).coords[0])
 def picks(j,direction):
  rest=0.;out={}
  while 0<=j<len(p):
   e,di,x,y=p[j];q.edge(e); width=track(c,e)[4]*abs(y-x)
   for cap in (150,350,700,1300,2400,4400,8000,10500):
    if rest<=cap<rest+width and e in q.graph.edges:
     f=(cap-rest)/width
     t=(x+(y-x)*f if direction>0 else y+(x-y)*f)
     out[cap]=(j,Port(e,di,t,'unchanged directional port'),(e,di,t,y) if direction>0 else (e,di,x,t))
   rest+=width;j+=direction
  return out
 A,Z=picks(f,-1),picks(f+1,1);print('anchors',tuple(A),tuple(Z),flush=True)
 out=[]; tried=0
 for k,j in itertools.product(A,Z):
  if abs(k-j)>2600:continue
  ai,x,ac=A[k];zi,y,zc=Z[j]
  v,_=q.search.pair([x],[y],pt(x),pt(y),'mixed',Budget(11500,6,16,3,.025),max_seconds=780,repeated=False)
  tried+=1
  if v['paths']:
   result=q.search.validate([p[:ai]+(ac,),[tuple(z) for z in v['paths'][0]['edges']],(zc,)+p[zi+1:]])
   if result:out.append(dict(anchors=[k,j],leg=result,local_path=v['paths'][0]['edges']))
  if out:break
 report=dict(graph=g['graph_sig'](),test_count=tried,source_node=b0,whole_replacement_before_hbb=out)
 print('D533 Jiamusi exact windows',tried,'success',len(out),flush=True)
 (P/'R222-d533-jiamusi-held.json').write_text(g['js'](report),encoding='utf8')
