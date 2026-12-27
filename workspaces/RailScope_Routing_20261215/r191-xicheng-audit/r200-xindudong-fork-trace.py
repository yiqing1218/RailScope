"""Inspect exactly why the legacy Xindudong station anchors fail, and follow real forks from both platform tracks."""
import collections,heapq,itertools,json,math
from pathlib import Path
P=Path(__file__).resolve().parent;W=P.parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import row
from throat import load_region
R=json.loads((P/'R199-xindudong-connector-ab.json').read_text('utf8'))
E=R['connector'];V='EWW'
S=json.loads((W/'r108-sichuan'/'r108-platforms.json').read_text('utf-8-sig'))[V]
with opened(BASE) as b,opened(CAN) as g:
 gs,_=sources(g); c=Scoped(g,b,())
 _,_,_,x,y,_=row(b,'station',V)
 load_region(c,(x-.12,y-.11,x+.12,y+.11))
 def mt(x1,y1,x2=x,y2=y):
  return 111195*math.hypot((x1-x2)*math.cos(math.radians((y1+y2)/2)),y1-y2)
 if E in c.graph.edges:raise AssertionError('unknown connector already admitted')
 # Diagnose on exact same nodes after allowing just the suspect edge in memory.
 def admit():
  a,z,m,fw,rv=g.execute('select from_node,to_node,meters,forward,reverse from edge where id=?',(E,)).fetchone()
  c.graph.edges[E]=(a,z,m,'crossover',fw,rv);c.search.crossing_sources[E]=R['connector_source']
  if fw:c.graph.adjacency[a].append((z,E,True))
  if rv:c.graph.adjacency[z].append((a,E,False))
 def trace(edge,f,dr,inside):
  # Search backwards by reversing outward walk and checking the original forward direction at every step.
  end=c.graph.edges[edge][int(dr) if not inside else int(not dr)]
  to=int(dr) if not inside else int(not dr)
  first=(edge,dr,float(to) if inside else f,f if inside else float(to))
  q=[(abs(f-to)*c.graph.edges[edge][2],0,end,first,[first])]
  seen={}; found={}; seq=itertools.count(1)
  while q and len(seen)<12000:
   cost,_,node,last,parts=heapq.heappop(q)
   key=(node,last[:2])
   if cost>=seen.get(key,1e100):continue
   seen[key]=cost
   xx,yy=c.graph.nodes[node]
   dst=mt(xx,yy)
   if dst>1730:
    if dst<5100 and abs(yy-y)>.009:
     s='north' if yy>y else 'south'
     # Retain lowest-cost witness for each distinct terminal directed edge.
     found.setdefault((s,last[0],last[1]),dict(side=s,meters=round(cost,1),outward_terminal=[xx,yy],edges=list(reversed(parts)) if inside else parts))
    continue
   if inside:
    # Build predecessor list only from graph edges already admitted. No coordinate joins.
    opts=incoming[node]
   else:opts=c.graph.adjacency[node]
   for nxt,e,qdr in opts:
    if e==last[0] or e in {v[0] for v in parts}:continue
    cand=(e,qdr,float(not qdr),float(qdr))
    a,z=(cand,last) if inside else (last,cand)
    if c.search.compatible(a,z):
     heapq.heappush(q,(cost+c.graph.edges[e][2],next(seq),nxt,cand,parts+[cand]))
  out=sorted(found.values(),key=lambda t:(t['side'],t['meters']))
  return {'sides':dict(collections.Counter(z['side'] for z in out)),
          'examples':[next((z for z in out if z['side']==side),None) for side in ('north','south')],
          'visits':len(seen),'limited':len(seen)>=12000}
 def graph_in():
  n=collections.defaultdict(list)
  for e,(u,v,m,cl,fw,rv) in c.graph.edges.items():
   if fw:n[v].append((u,e,True))
   if rv:n[u].append((v,e,False))
  return n
 out={}
 for mode in ('strict','pilot'):
  if mode=='pilot':admit()
  incoming=graph_in()
  for e,_,f,p,*_ in S:
   for di in (True,False):
    key=(mode,e,di)
    out[key]=dict(mode=mode,platform=p,edge=e,fraction=f,direction=di,arrival=trace(e,f,di,True),departure=trace(e,f,di,False))
 for q in out.values():
  q['north_to_south']=bool(q['arrival']['sides'].get('north') and q['departure']['sides'].get('south'))
  q['south_to_north']=bool(q['arrival']['sides'].get('south') and q['departure']['sides'].get('north'))
  print(q['mode'],q['platform'],q['direction'],q['arrival']['sides'],q['departure']['sides'],q['north_to_south'],q['south_to_north'])
 diagnostics=[]
 for lid in R['old_leg_checks']:
  st=b.execute("select edges from leg where id=?",(int(lid),)).fetchone()[0]
  L=[tuple(x) for x in json.loads(st) if abs(x[2]-x[3])>1e-8]
  misses=[]
  for e,d,*_ in L:
   failure=None if e==E else c.edge(e)
   if failure:misses.append(dict(edge=e,src=gs(e)[0],why=failure))
   elif not c.graph.edges[e][4 if d else 5]:misses.append(dict(edge=e,src=gs(e)[0],why='direction'))
  if not misses:
   misses=[dict(incoming=gs(a[0])[0],outgoing=gs(z[0])[0],reason='incompatible_exact_port') for a,z in itertools.pairwise(L) if not c.search.compatible(a,z)]
  diagnostics.append(dict(leg=int(lid),invalid=misses))
 print(diagnostics)
result=dict(graph=R['graph'],read_only=True,trace=list(out.values()),old_leg_first_rules=diagnostics)
(P/'R200-xindudong-fork-trace.json').write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')),encoding='utf8')
