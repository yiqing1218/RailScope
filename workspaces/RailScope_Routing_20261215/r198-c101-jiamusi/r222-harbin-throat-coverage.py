"""Read-only Harbin throat repair: shared platform contacts, exact signed outer ports."""
import collections,functools,itertools,json,math,runpy
from pathlib import Path
from shapely.geometry import Point
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
globals().update({k:g[k] for k in ('opened','BASE','CAN','Scoped','js','graph_sig','calls')})
from frontier_exact import contact,rail_rows,sources,track,travel,from_wkb
from throat import Budget,Port,load_region
N='osm:node:9808277555'; SD='2026-12-03'; TD='2026-12-18'
D=json.loads((P/'R204-cross-date-repair-index.json').read_text('utf8'))
G=next(v for v in D['rank'] if N in v['nodes'])
J={k:v for f in ('formal-1203-crossing-quarantine.json','formal-1203-crossing-quarantine-dependent.json') for v in json.loads((P/f).read_text('utf8'))['runs'] if (k:=v['run'].rsplit(':',1)[-1]) in G['source_trip_keys'] and v['run'].startswith('GTFS:20261203:')}
with opened(BASE) as b,opened(CAN) as c:
 assert graph_sig()==D['summary']['graph'] and len(J)==32
 a=b.execute("select x,y from station where id='HBB'").fetchone(); print('HBB station',a,flush=True)
 C=Scoped(c,b,());gs,_=sources(c)
 # Preload just Harbin connecting station approaches, never the nationwide graph.
 box=(a[0]-.22,a[1]-.17,a[0]+.22,a[1]+.17)
 load_region(C,box)
 @functools.cache
 def pt(id0,f):
  y=gs(id0)[1].interpolate(f,normalized=True);return tuple(y.coords[0])
 def anchor(path,metros,reverse):
  for i in range(len(path))[::(-1 if reverse else 1)]:
   e,d,f,z=path[i]; q=track(c,e)
   if not q:return
   m=q[4]*abs(f-z)
   if m>=metros:
    t=z-(z-f)*metros/max(m,.0001) if reverse else f+(z-f)*metros/max(m,.0001)
    return i,Port(e,d,t,'fixed'),(e,d,f,t) if reverse else (e,d,t,z)
   metros-=m
 def span(row):
  p=pt(row.edge,row.fraction);return p
 ports=[]
 sx=111195*math.cos(a[1]*math.pi/180);near=Point(a)
 for e,w in rail_rows(c,(a[0]-800/sx,a[1]-.0105,a[0]+800/sx,a[1]+.0105)):
  if C.edge(e):continue
  sh=from_wkb(bytes(w)); m=C.graph.edges[e][2];f=sh.project(near,normalized=True)
  candidate=[]
  for at in sorted({f+x/m for x in (0,-35,35,-90,90,-175,175)}|{.15,.35,.55,.75,.95}):
   if not .000001<at<.999999:continue
   z=contact(c,gs,'HBB',e,at)
   if not z['positive']:continue
   x1,y1=z['xy']; dd=math.hypot((x1-a[0])*sx,(y1-a[1])*111195)
   face=min((p['distance_m'] for p in z['faces'] if p['adjacent']), default=3.5)
   candidate.append((dd+.7*face,at,z))
  if not candidate:continue
  dd,at,z=min(candidate,key=lambda x:x[0])
  for d in (True,False):
   if C.graph.edges[e][4 if d else 5]:ports.append((dd,Port(e,d,at,'positive HBB platform'),z))
 ports.sort(key=lambda x:x[0]);print('HBB platform options',len(ports),[(u.edge[:8],u.direction,w['way']) for _,u,w in ports],flush=True)
 M=[x[1] for x in ports]
 CMap={tuple((x.edge,x.direction,x.fraction)):z for _,x,z in ports}
 @functools.lru_cache(280)
 def search(B,A,order):
  if C.edge(A.edge): return {},True
  # One bounded wave per directional fixed anchor; retain terminal port evidence.
  left,right=([A],M) if order=='in' else (M,[A])
  p,z=(span(A),a) if order=='in' else (a,span(A))
  r,_=C.search.pair(left,right,p,z,'mixed',Budget(14500,max(16,len(M)),max(30,len(M)+3),4,.022),max_seconds=1100,repeated=False)
  out={}
  for v in r['paths']:
   path=tuple(map(tuple,v['edges'])); x=path[-1] if order=='in' else path[0]; k=(x[0],x[1],x[3 if order=='in' else 2])
   if k in CMap and k not in out:out[k]=path
  return out, any(t['exhausted'] for mode in ('forward','reverse') for t in r.get(mode,[]))
 def ts(path,train):
  cap=380 if train[0] in 'GDCS' else 180
  return sum(3.6*C.graph.edges[e][2]*abs(f-z)/
   min(cap,C.cap[e] or (60 if C.graph.edges[e][3] in ('yard','siding','crossover') else 120 if C.graph.edges[e][3]=='conventional' else 250)) for e,d,f,z in path)
 rows={}; witnesses={}; audits=[]
 for key in sorted(J,key=lambda k:(not k.endswith('D52200'),not k.endswith('D53305'),k)):
  q=J[key];rid=q['run'];code=q['code']; S=calls(b,rid); i=next(z[0] for z in S if z[1]=='HBB')
  if not 0<i<len(S)-1: continue
  legs=b.execute('select distinct start,end,leg from quarantine_crossing_motion_v1 where run=? and stationary=0 order by start,end,leg',[rid]).fetchall()
  assert len(legs)==len(S)-1
  L=[tuple(tuple(t) for t in json.loads(b.execute('select edges from leg where id=?',[x[2]]).fetchone()[0]) if abs(t[2]-t[3])>1e-8) for x in legs]
  P0,Q=L[i-1:i+1]
  selected=None; kept=[];searched=[]; nbudget=False
  for h,j in ((4000,4650),(7200,7900),(10500,11600),(14500,15000)):
   H=anchor(P0,h,True);K=anchor(Q,j,False)
   if not H or not K:continue
   u,p,pc=H;v,z,zc=K
   if (p,z) in searched:continue
   searched.append((p,z))
   W,w=search(h,p,'in');Y,y=search(j,z,'out');nbudget|=(w or y)
   p0=P0[:u]+(pc,);q0=(zc,)+Q[v+1:]
   for f in sorted(W.keys()&Y.keys()):
    aa=p0+W[f];bb=Y[f]+q0
    if any(C.edge(x[0]) for pp in (aa,bb) for x in pp):continue
    p1=C.search.validate([aa]);q1=C.search.validate([bb])
    if not p1 or not q1 or not C.search.validate([p1,q1]):continue
    test=[ts(p1,code),ts(q1,code)];budget=[legs[n][1]-legs[n][0] for n in (i-1,i)]
    if any(t>k for t,k in zip(test,budget)):continue
    changed=L[:i-1]+[p1,q1]+L[i+1:]
    outside=[(k,x[0],C.edge(x[0])) for k,l in enumerate(changed) for x in l if C.edge(x[0])]
    whole=False if outside else bool(C.search.validate(changed))
    aa=tuple(aa0 for aa0 in W[f]); bb=tuple(bb0 for bb0 in Y[f]); kk=g['h']([aa,bb])[:20]
    candidate=dict(signature=kk,face=CMap[f],windows=[h,j],lower_bounds_s=[round(x,3) for x in test],planned_s=budget,strict_whole=whole,other_blocked=outside[:12])
    kept.append((candidate,p1,q1,aa,bb))
   if any(v[0]['strict_whole'] for v in kept) or len(kept)>=5:break
  if kept:
   c0,p1,q1,aa,bb=min(kept,key=lambda x:(not x[0]['strict_whole'],sum(x[0]['lower_bounds_s']),x[0]['signature']))
   witnesses.setdefault(c0['signature'],dict(inbound=aa,outbound=bb,face=c0['face'],windows=c0['windows']))
   selected=dict(c0,legs=[i-1,i],archive_leg_ids=[legs[i-1][2],legs[i][2]],replacement=[p1,q1])
  inp=next(x for x in q['proof'] if x[0]==N)
  match18=next((x for x in D['records'][key]['date_index'] if x[0]==TD),None)
  dated=[]
  for d,run0 in [(SD,rid)]+([(TD,match18[1])] if match18 and match18[2]=='same_stations_and_clock' else []):
   assert calls(b,run0)==S
   rr=b.execute('select corridor,reason from run where id=? and day=?',[run0,d]).fetchone()
   dated.append(dict(day=d,run=run0,formal_current_corridor=rr[0],readback=rr[1]))
  r=dict(code=code,original_signed=[inp[1:3],inp[3:5]],archive_footprint=D['records'][key]['footprint'],options=len(kept),
         attempts=len(searched),budget_limit_seen=nbudget,selected=selected,dated=dated)
  rows[key]=r
  print(code,len(kept),bool(selected and selected['strict_whole']),[(v['day'],v['formal_current_corridor'] is not None) for v in dated],flush=True)
  (P/'R222-harbin-throat-coverage.json').write_text(js(dict(graph=graph_sig(),transfer=N,current_formal_writes=0,platform_options=[z for _,_,z in ports],rows=rows,shared_witnesses=witnesses))+'\n',encoding='utf8')
