import runpy,json,itertools,sqlite3,math
from pathlib import Path
from shapely.geometry import Point
P=Path(__file__).resolve().parent
k=runpy.run_path(str(P/'apply-dated-reuse.py'));globals().update({x:k[x] for x in ('opened','CAN','js','graph_sig','Scoped')})
from frontier_exact import sources,contact,travel,rail_rows,from_wkb
from throat import load_region,Port,Budget
F=P/'r209-g301-preview-verified'
T=json.loads((P/'R210-g301-platform-and-line-witness.json').read_text('utf8'))
with sqlite3.connect((F/'research.sqlite').as_uri()+'?mode=ro',uri=True) as b,opened(CAN) as g:
 GS,_=sources(g); R='GTFS:20261203:240000G30140'
 L=[tuple(map(tuple,json.loads(b.execute('select edges from leg where id=?',(i,)).fetchone()[0]))) for i in json.loads(b.execute('select parts from corridor').fetchone()[0])]
 S=b.execute('select stop.station,station.name,stop.code,stop.arrival,stop.departure from stop join station on stop.station=station.id where stop.run=? order by stop.seq',(R,)).fetchall()
 x0,y0=T['station_evidence'][4]['base']['xy']
 nearby=list(rail_rows(g,(x0-.035,y0-.035,x0+.035,y0+.035)))
 allowed={e for e,wkb in nearby if g.execute("select class from entity where id=? and kind='rail'",(e,)).fetchone()==('yard',) and from_wkb(bytes(wkb)).distance(Point(x0,y0))<.033}
 print('isolated station-yard admitted tracks',len(allowed),flush=True); q=Scoped(g,b,allowed);assert not any(q.edge(e) for p in L for e,*_ in p)
 def pt(e,f):
  p=GS(e)[1].interpolate(f,normalized=True);return p.x,p.y
 def size(e):return q.graph.edges[e][2]
 def anchor(R,X,d):
  for i in range(len(R))[::d]:
   e,s,f,z=R[i]; A=size(e)*abs(z-f)
   if A>=X:
    n=((z-f)*X/max(A,.0001)+f) if d==1 else (z-(z-f)*X/max(A,.0001))
    return i,Port(e,s,n,'unchanged fixed directed anchor')
   X-=A
  return None
 def se(p,t,clip=None,sec=500):
  a=(pt(p.edge,p.fraction));z=pt(t.edge,t.fraction)
  if p.edge==t.edge:
   if p.direction==t.direction and (t.fraction-p.fraction)*(1 if p.direction else -1)>1e-7:return [((p.edge,p.direction,p.fraction,t.fraction),)]
   return []
  raw,_=q.search.pair([p],[t],a,z,'mixed',Budget(11500,6,19,3,.018),max_seconds=sec,repeated=False)
  return [tuple(map(tuple,v['edges'])) for v in raw['paths']]
 def halt(move,o,p):
  a,z=move,move+1
  for i,p0 in zip((a,z),p):
   if not 0<travel(q,p0,'G301')<=S[i+1][3]-S[i][4]:return False
  return True
 proofs={}
 for i in (4,):
  st,name,code,_,_=S[i]
  x,y=T['station_evidence'][i]['base']['xy']
  p=Point(x,y); sy=math.cos(y*math.pi/180)*111195
  A=(x-450/sy,y-.004,x+450/sy,y+.004)
  load_region(q,(x-.065,y-.053,x+.065,y+.053))
  opts={}
  for e,W in rail_rows(g,A):
   if q.edge(e) or e not in q.graph.edges:continue
   ge=from_wkb(bytes(W)); f=ge.project(p,normalized=True)
   for t in sorted({f+o/max(size(e),.01) for o in (0,-40,40,-95,95,-180,180)} | {.15,.35,.55,.75,.95}):
    if not 1e-6<t<1-1e-6:continue
    c=contact(g,GS,st,e,t)
    if not c['positive']:continue
    dist=111195*math.hypot((c['xy'][0]-x)*math.cos(y*math.pi/180),c['xy'][1]-y)
    for d in (True,False):
     if not q.search.validate([[(e,d,t-.0000002 if d else t+.0000002,t)]]):continue
     K=(e,d)
     z=opts.get(K)
     if z is None or dist<z[0]:opts[K]=(dist,Port(e,d,t,'positive mapped platform-face geometry'),c)
  opts=sorted(opts.values(),key=lambda p:p[0])[:36]
  print(name,'boarding candidates',[(round(X),t.edge,t.direction,c['way'],c['positive']) for X,t,c in opts],flush=True)
  for W in (1200,3000,6300,9750):
   A=None if i==0 else anchor(L[i-1],W,-1)
   Z=anchor(L[i],W,1)
   if not Z:continue
   iz,bp=Z; out=L[i]; suff=((bp.edge,bp.direction,bp.fraction,out[iz][3]),)+out[iz+1:]
   if A:
    ia,ap=A;inc=L[i-1];pref=inc[:ia]+((ap.edge,ap.direction,inc[ia][2],ap.fraction),)
   for dist,t,c0 in opts:
    for b in se(t,bp):
     B=q.search.validate([b,suff])
     if not B or travel(q,B,'G301')>S[i+1][3]-S[i][4]:continue
     if i==0:
      all0=[B]+L[1:]
      if not q.search.validate(all0):continue
      proofs[i]=dict(new=[B],witness=c0,width=W);break
     if not A:continue
     for a in se(ap,t):
      A0=q.search.validate([pref,a])
      if not A0 or not halt(i-1,i,(A0,B)):continue
      all0=L[:i-1]+[A0,B]+L[i+1:]
      if not q.search.validate(all0):continue
      proofs[i]=dict(new=[A0,B],witness=c0,width=W);break
     if i in proofs:break
    if i in proofs:break
   if i in proofs:break
  if i in proofs:
   proofs[i]['yard_used']=[(e,q.sources[e]) for e in sorted({r[0] for p0 in proofs[i]['new'] for r in p0}&q.created)]
   print('ACTIVE YARD EXCEPTIONS USED',proofs[i]['yard_used'],flush=True)
   print('VERIFIED',name,proofs[i]['witness']['way'],proofs[i]['witness']['positive'],proofs[i]['width'],flush=True)
  (P/'R216-g301-xinyang-window-proof.json').write_text(js(proofs),'utf8')
