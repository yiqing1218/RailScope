import runpy,json,itertools,sqlite3,math
from pathlib import Path
P=Path(__file__).resolve().parent
k=runpy.run_path(str(P/'apply-dated-reuse.py'));globals().update({x:k[x] for x in ('opened','CAN','js','graph_sig')})
from frontier_exact import sources,contact
from shapely.geometry import Point
F=P/'r209-g301-preview-verified'
def src(g, e):
 return g.execute("select e.meters,q.source_ref,a.source_ref,z.source_ref from edge e join entity q on q.id=e.id join node a on a.id=e.from_node join node z on z.id=e.to_node where e.id=?",(e,)).fetchone()
def lines(g,e):
 return g.execute("select distinct l.name,l.source_ref from line_member m cross join entity l on l.id=m.line_id where m.member_id=? and l.kind='line' order by l.name",[e]).fetchall()
with sqlite3.connect((F/'research.sqlite').as_uri()+'?mode=ro',uri=True) as b,opened(CAN) as g:
 gs,_=sources(g); R='GTFS:20261203:240000G30140'
 L=[json.loads(b.execute('select edges from leg where id=?',(i,)).fetchone()[0]) for i in json.loads(b.execute('select parts from corridor').fetchone()[0])]
 S=b.execute('select stop.station,station.name,stop.code from stop join station on stop.station=station.id where stop.run=? order by stop.seq',(R,)).fetchall()
 cs=json.loads((P/'R209-g301-first-leg-search.json').read_text('utf8'))['cases']
 C=[]; parts=[]
 def seg(p):
  for e,di,u,v in p:
   s=src(g,e)
   a,z=s[2:] if di else s[2:][::-1]
   yield dict(edge=e,way=s[1],from_node=a,to_node=z,direction=di,start=u,end=v,meters=s[0]*abs(v-u),memberships=lines(g,e))
 for i,p in enumerate(L[:2]):parts.append(list(seg(p)) if i==0 else list(seg(p))[:18])
 print('FIRST',[(v['way'],v['from_node'],v['to_node'],round(v['meters'],1),[x[0] for x in v['memberships']]) for v in parts[0]],flush=True)
 for i,(st,name,code) in enumerate(S):
  focal=L[i][0] if i<len(L) else L[-1][-1]
  e=focal[0];f=focal[2] if i<len(L) else focal[3]
  c=contact(g,gs,st,e,f)
  if i==0:
   c['origin_alternatives']=[dict(archive_leg=q['origin_source_leg'],contact=contact(g,gs,st,q['first'][0][0],q['first'][0][2])) for q in cs if q['strict_whole']]
  u=[]
  if not c['positive']:
   for pi,d in ((i-1,-1),(i,1)):
    if pi<0 or pi>=len(L):continue
    span=0
    for E,di,lo,hi in (L[pi] if d>0 else L[pi][::-1]):
     first,last=(lo,hi) if d>0 else (hi,lo)
     M=src(g,E)[0]; length=M*abs(lo-hi)
     for tt in range(15,601,20):
      A=tt-span
      if not 0<A<length: continue
      z=first+(last-first)*(A/length)
      m=contact(g,gs,st,E,z)
      if m['positive']:u.append(dict(offset_m=d*tt,contact=m))
     span+=length
     if span>=600:break
  print(name,'base',c['way'],c['positive'],[(v['platform'],v['reason'],v['distance_m']) for v in c['faces']],'alt',[(x['offset_m'],x['contact']['positive']) for x in u],flush=True)
  C.append(dict(name=name,code=code,base=c,same_route_platform_candidates=u))
 (P/'R210-g301-platform-and-line-witness.json').write_text(js(dict(map_version=graph_sig(),station_evidence=C,first_and_second_head=parts)),'utf8')
