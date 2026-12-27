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
 data=json.loads((P/'R188-station-face-paired.json').read_text('utf8'))
 def reachable(source,strict):
  init=(source[0],source[1]); Q=[(0.,init)]; dist={init:0.}; prev={}
  while Q:
   val,edge=heappop(Q)
   if val!=dist[edge]:continue
   ei,di=edge
   es=c.graph.edges[ei];nn=es[int(di)]
   for _,ej,dj in c.graph.adjacency[nn]:
    if ej==ei:continue
    x=(ej,dj)
    if strict and not c.search.turn(nn,edge,x):continue
    cost=val+c.graph.edges[ej][2]
    if cost<dist.get(x,float('inf')):dist[x]=cost;prev[x]=edge;heappush(Q,(cost,x))
  return dist,prev
 def clips(prev,source,key,f):
  chain=[key]
  while chain[-1]!=source[:2]:chain.append(prev[chain[-1]])
  chain.reverse()
  arr=[(e,d,float(not d),float(d)) for e,d in chain]
  arr[0]=(*arr[0][:2],source[2],arr[0][3]);arr[-1]=(*arr[-1][:3],f)
  return arr
 options={}
 for v in j['results']:
  rid=v['id']; day=v['day']
  L=[tuple(map(tuple,p)) for p in v['whole']['paths']]
  for p in L:
   for e,*_ in p:c.edge(e)
  source=L[4][0]
  if source not in options:
   options[source]=[reachable(source,True),reachable(source,False)]
  (strict,pr),(loose,_)=options[source]
  targets=[]
  for h in data['ports']['TJH']:
   for dr in h['directions']:
    target=(h['edge'],dr)
    targets.append(dict(way=h['way'],dir=dr,f=h['f'],strict_reachable=target in strict,direction_only=target in loose,signed_track=target))
  out['results'].append(dict(id=rid,day=day,station='TJH',exact_start=source,strict_state_count=len(strict),direction_state_count=len(loose),known_pass_track=L[4][-1],targets=targets))
  print(day,len(strict),len(loose),'exact targets reachable',sum(x['strict_reachable'] for x in targets),sum(x['direction_only'] for x in targets),flush=True)
 (P/'R188-tongling-directed-reachability.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
