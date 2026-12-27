import pathlib, json, math, itertools, collections, sys
from functools import lru_cache
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
old=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel, canon, row
from inventory import rail_rows,track
from independent_scoped import load_region
from rail_batch_search import Port,Budget
from shapely.geometry import Point
places={5:'TJH',6:'OMH'}
j=json.loads((old/'r184-g7594-anqing-exact-anchor.json').read_text('utf8'))
scope=graph_sig();assert j['graph']==scope
out={'graph':scope,'formal':{},'ports':{},'results':[],'formal_writes':0,'rules':'unchanged direction, dates and original stops; exact directed boundary; signed source clips; platform screening unchanged'}
def pp(x,arrival):
 return Port(x[0],x[1],x[3 if arrival else 2],'')
with opened(BASE) as b,opened(CAN) as g:
 c=Scoped(g,b,());gs,_=sources(g)
 for day in ('2026-12-03','2026-12-18'):
  out['formal'][day]=list(b.execute("select count(corridor),count(*) from run where day=? and record='dated_plan'",(day,)).fetchone())
 coords={s:row(b,'station',s)[3:5] for s in ['AQH','TJH','OMH','NKH']}
 x,y=zip(*coords.values())
 load_region(c,(min(x)-.10,min(y)-.18,max(x)+.1,max(y)+.12))
 @lru_cache(None)
 def ct(s,e,f):return contact(g,gs,s,e,f)

 jnew=json.loads((P/'R188-station-face-paired.json').read_text('utf8'))
 result=[]
 for v in j['results']:
  sid=v['id'];day=v['day'];ss=stops(b,sid);p=[tuple(map(tuple,seg)) for seg in v['whole']['paths']]
  om=min((r for r in jnew['results'] if r['id']==sid and r['station']=='OMH' and r['complete']),key=lambda r:r['port']['f'])
  a=om['complete'][0]; p[5:7]=[tuple(map(tuple,a['in_path'])),tuple(map(tuple,a['out_path']))]
  for seg in p:
   for e,*_ in seg:c.edge(e)
  assert c.search.validate(p)
  oldleg=p[4]
  dt=ss[5][4]-ss[4][5]
  lens=[c.graph.edges[e][2]*abs(z-f) for e,d,f,z in oldleg]
  gates={};v0=0
  for idx in range(len(lens)-1,-1,-1):
   v0+=lens[idx]
   for m in [1000,3000,8000,15000]:
    if v0>=m and m not in gates:gates[m]=idx
  for m,k in gates.items():
   source=oldleg[k]; prefix=oldleg[:k]
   if not prefix:continue
   gp=gs(source[0])[1].interpolate(source[2],normalized=True); geo=(gp.x,gp.y)
   left_time=travel(c,prefix,'G7594')
   if not 0<left_time<dt:continue
   # Test physical branches near the station, keeping the incoming route to this exact point.
   olist=[]
   for h in jnew['ports']['TJH']:
    u=ct('TJH',h['edge'],h['f'])['xy']
    for d in h['directions']:
     start=pp(source,False);port=Port(h['edge'],d,h['f'],h['way'])
     ans,_=c.search.pair([start],[port],geo,u,'fast',Budget(24000,28,90,18,.11),max_seconds=dt-left_time,repeated=False)
     results=[]
     for opt in ans['paths']:
      lim=tuple(map(tuple,opt['edges']))
      combined=prefix+lim
      if not c.search.validate([combined]) or not 0<travel(c,combined,'G7594')<=dt:continue
      results.append(dict(path=lim,secs=travel(c,combined,'G7594')))
      if len(results)>=2:break
     olist.append(dict(port=h,direction=d,reason=ans['reason'],sol=results,exhausted=any(x.get('exhausted') for s in ('forward','reverse') for x in ans.get(s,[]))))
   result.append(dict(id=sid,day=day,cut_m=m,cut_index=k,incoming=source,clocks=[left_time,dt],tested=olist,positive=sum(bool(a['sol']) for a in olist)))
   print(day,m,collections.Counter(t['reason'] for t in olist),result[-1]['positive'],flush=True)
   (P/'R188-tongling-preserved-approach.json').write_text(json.dumps(dict(graph=scope,recheck=result,formal_writes=0),ensure_ascii=False,separators=(',',':')),encoding='utf8')
