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

 from heapq import heappush,heappop
 fresh=json.loads((P/'R188-station-face-paired.json').read_text('utf8'))
 def forward(source):
  init=source[:2];Q=[(0.,init)];dist={init:0.};prev={}
  while Q:
   val,edge=heappop(Q)
   if val!=dist[edge]:continue
   ei,di=edge; nn=c.graph.edges[ei][int(di)]
   for _,ej,dj in c.graph.adjacency[nn]:
    if ej==ei or not c.search.turn(nn,edge,(ej,dj)):continue
    x=(ej,dj)
    cost=val+c.graph.edges[ej][2]
    if cost<dist.get(x,float('inf')):
     dist[x]=cost;prev[x]=edge;heappush(Q,(cost,x))
  return dist,prev
 def clips(prev,source,target):
  if target[:2]==source[:2]:
   return [(source[0],source[1],source[2],target[3])]
  if target[:2] not in prev:return None
  chain=[target[:2]]
  while chain[-1]!=source[:2]:chain.append(prev[chain[-1]])
  chain.reverse()
  arr=[(e,d,float(not d),float(d)) for e,d in chain]
  arr[0]=(*arr[0][:2],source[2],arr[0][3]);arr[-1]=(*arr[-1][:3],target[3])
  return [a for a in arr if abs(a[3]-a[2])>1e-7]
 cache={}
 for v in j['results']:
  rid=v['id'];day=v['day'];ss=stops(b,rid)
  L=[tuple(map(tuple,p)) for p in v['whole']['paths']]
  ah=min((r for r in fresh['results'] if r['id']==rid and r['station']=='OMH' and r['complete']),key=lambda r:r['port']['f'])['complete'][0]
  L[5:7]=[tuple(map(tuple,ah['in_path'])),tuple(map(tuple,ah['out_path']))]
  for p in L:
   for e,*_ in p:c.edge(e)
  source=L[4][0]; goal=L[5][-1]
  dt=[ss[5][4]-ss[4][5],ss[6][4]-ss[5][5]]
  if source[:2] not in cache:cache[source[:2]]=forward(source)
  bests=[]
  for h in fresh['ports']['TJH']:
   for d in h['directions']:
    f=h['f'];port=(h['edge'],d,f,f)
    c1=clips(cache[source[:2]][1],source,port)
    if not c1 or not c.search.validate([c1]):continue
    if port[:2] not in cache:cache[port[:2]]=forward(port)
    c2=clips(cache[port[:2]][1],port,goal)
    t1=travel(c,c1,'G7594')
    strict=bool(c2 and c.search.validate([c1,c2]))
    t2=travel(c,c2,'G7594') if c2 else None
    chain=L[:4]+[c1,c2]+L[6:] if strict else None
    joined=c.search.validate(chain) if chain else None
    secs_ok=t1<=dt[0] and t2 is not None and t2<=dt[1]
    no_repeat=bool(joined and len({r[0] for r in joined})==len(joined))
    extra=sum(c.graph.edges[e][2]*abs(z-a) for e,d,a,z in c1)
    res=dict(track=h,forward=d,minutes=round(t1/60,2),left_distance_km=round(extra/1000,3),right_minutes=round(t2/60,2) if t2 else None,limits=dt,strict_local=strict,whole_no_repeat=no_repeat,admitted=bool(secs_ok and no_repeat),in_path=c1,out_path=c2)
    bests.append(res)
  out['results'].append(dict(id=rid,day=day,alternatives=bests))
  print(day,[(r['track']['way'],r['forward'],r['minutes'],r['right_minutes'],r['admitted']) for r in bests],flush=True)
 (P/'R188-tongling-witness-timing.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
