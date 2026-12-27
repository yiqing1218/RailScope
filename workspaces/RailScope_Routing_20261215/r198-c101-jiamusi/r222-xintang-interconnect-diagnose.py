"""Diagnostic only: identify the exact station-contained yard clips needed by Xintang inter-field joints."""
import json,runpy,collections
from pathlib import Path
p=Path(__file__).resolve().parent
g=runpy.run_path(str(p/'apply-dated-reuse.py')); m=g['opened'](g['CAN']); b=g['opened'](g['BASE'])
from frontier_exact import sources,rail_rows,contact
from throat import load_region
from directed_port_witnesses import directed_port_witnesses as follow
gs,_=sources(m); B=(113.579,23.127,113.626,23.15)
sbox=(113.590,23.132,113.613,23.141)
yard=set()
for e,_ in rail_rows(m,sbox):
 if m.execute('select class from entity where id=?',[e]).fetchone()==('yard',):yard.add(e)
c=g['Scoped'](m,b,yard);load_region(c,B)
x=json.loads((p/'R222-xintang-guangshan-field-local-v2.json').read_text('utf8'))['guarded_fields']
allowed=dict(c.graph.edges)
def ps(portid,f):
 z=allowed[portid];return [(portid,h,f) for h in (True,False) if z[4 if h else 5]]
def targets():
 a=[]
 for e,edge in allowed.items():
  w=gs(e)[0]
  if w not in ('osm:way:1074699415','osm:way:1074699416'):continue
  X=gs(e)[1].interpolate(.45,normalized=True)
  if not 113.585<=X.x<=113.595:continue
  for h in True,False:
   if edge[4 if h else 5]:a.append((e,h,.45))
 return a
for e in sorted(yard):
 if e in x or e not in allowed or allowed[e][2]<90:continue
 hits=[]
 for f in (.13,.23,.33,.43,.53,.63,.73,.83):
  q=contact(m,gs,'XWQ',e,f)
  v=set(q['positive']).intersection(('osm:way:1308560290','osm:way:1308560298'))
  if v:hits.append((f,sorted(v)[0]))
 if len(hits)>=3:x[e]=hits[len(hits)//2]
print('all viable Guangshan-field berths',[(e,gs(e)[0],q) for e,q in x.items()],flush=True)
source=targets(); destination=[a for e,(f,_) in x.items() if e in allowed for a in ps(e,f)]
result=[]
for a,b0,d in ((source,destination,'east'),(destination,source,'west')):
 for u in a:
  Q,_=follow(allowed,c.graph.adjacency,c.search.turn,u,tuple(b0))
  for z,(meters,L) in Q.items():
   if meters>6500 or not c.search.validate([L]):continue
   used=[(r[0],gs(r[0])[0],r[1]) for r in L if r[0] in yard]
   result.append(dict(direction=d,start=u,end=z,meters=round(meters,1),specific_yard=used,clips=L))
summary={'zone_yard_edges_only_for_diagnosis':len(yard),'directed_crossover_proposals':result,
         'raw_formal_touched':False,'geometry_published':False,'strict_if_exactly_reviewed':False}
out=p/'R222-xintang-xifield-interconnect-all-faces.json'
with out.open('x',encoding='utf8') as f: f.write(g['js'](summary))
print('starts',len(source),'berths',len(destination),'count',collections.Counter(v['direction'] for v in result))
for d in ('east','west'):
 for r in sorted((m for m in result if m['direction']==d),key=lambda r:(len(r['specific_yard']),r['meters']))[:3]:
  print(r['direction'],r['meters'],r['specific_yard'],flush=True)
