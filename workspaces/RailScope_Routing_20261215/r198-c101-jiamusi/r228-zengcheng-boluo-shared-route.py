"""Try both exact station-face corrections without modifying the official map or allowing unrelated sidings."""
import functools, math, runpy
from pathlib import Path
P=Path(__file__).resolve().parent
base=P/'r222-xintang-guangshan-field-local.py'
src=base.read_text('utf-8-sig').split('rank=[]')[0]
src=src.replace("c=g['Scoped'](m,b,set(draft)|approach)", """
pins=g['rd'](p/'R228-guangshan-zengcheng-boluo-faces-v2.json')
assert pins['graph']==g['graph_sig']()
witnesses={s:d['true_positive_face_ports'] for s,d in pins['station_results'].items()}
ports_guard={e for d in witnesses.values() for e in d}
for s,d in witnesses.items():
 for e,j in d.items():
  assert j['source']==gs(e)[0]
  assert set(j['platforms'])<=set(contact(m,gs,s,e,j['frac'])['positive'])
c=g['Scoped'](m,b,set(draft)|approach|ports_guard)
""")
src=src.replace("i in draft or i in approach)", "i in draft or i in approach or i in ports_guard)")
ns=dict(__file__=str(base));exec(compile(src,str(base),'exec'),ns)
g,c,K,original=map(ns.get,('g','c','K','ports'))
@functools.cache
def ports(s):
 if s not in ns['witnesses']:return original(s)
 return {(e,d,j['frac']):j['platforms'] for e,j in ns['witnesses'][s].items() if e in K
         for d in (True,False) if K[e][4 if d else 5]}
ns['ports']=ports
links=functools.cache(ns['links']); chains=[('GGQ','XWQ',s) for s in ('ZCA','BOA')]
rows=[]
for chain in chains+[tuple(reversed(q)) for q in chains]:
 a,x,z=chain;l,r=links(a,x),links(x,z); pairs=[]
 for f,t,met,L in l:
  for u,v,ms,R in r:
   if t!=u or not c.search.validate([L,R]):continue
   pairs.append(dict(entry=f,stop=t,exit=v,edges=[L,R],
      faces=[ports(a)[f],ports(x)[t],ports(z)[v]],distance_m=met+ms))
 rows.append(dict(chain=chain,left=len(l),right=len(r),joint=len(pairs),witnesses=sorted(pairs,key=lambda q:q['distance_m'])[:16]))
 print(chain,len(l),len(r),len(pairs),flush=True)
g['save'](P/'R228-zengcheng-boluo-shared-route.json',dict(graph=g['graph_sig'](),isolated_only=True,formal_writes=0,rows=rows))
