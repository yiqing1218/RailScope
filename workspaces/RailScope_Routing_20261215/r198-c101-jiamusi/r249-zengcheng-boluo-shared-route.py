"""Try both exact station-face corrections without modifying the official map or allowing unrelated sidings."""
import functools, inspect, json, runpy, sys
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
port_leads={
 'ZCA':{1531338527,1531338534,1531338533,1531338540,1531338541},
 'BOA':{1390967635,1390967636,1390967637,1390967638},
}
side_edges={}
for s,ids in port_leads.items():
 for ref in (f'osm:way:{n}' for n in ids):
  for e,met,a,z in m.execute("select k.id,k.meters,k.from_node,k.to_node from entity t join edge k using(id) where t.source_ref=? and t.status='operating' and k.meters<240",(ref,)):
   side_edges[e]=(ref,a,z)
ports_guard |= set(side_edges)
class DiagnosticScope(g['Scoped']):
 @functools.lru_cache(None)
 def edge(self,e):
  why=super().edge(e)
  if why!='track_class_not_admitted:spur' or e not in ports_guard:return why
  p=self.g.execute("select t.source_ref,t.class,k.from_node,k.to_node,k.meters,k.forward,k.reverse,o.tags from entity t join edge k using(id) join source_object o on o.ref=t.source_ref where t.id=? and t.status='operating'",(e,)).fetchone()
  if not p:return why
  sr,cl,a,z,met,f,r,raw=p
  q=json.loads(raw)
  if q.get('railway')!='rail' or q.get('service')!='spur' or q.get('access') in ('no','private') or q.get('passenger')=='no' or q.get('railway:traffic_mode')=='freight':return why
  self.graph.edges[e]=(a,z,met,cl,f,r);self.cap[e]=60
  self.sources[e]=sr;self.search.crossing_sources[e]=sr;self.created.add(e)
  return None
c=DiagnosticScope(m,b,set(draft)|approach|ports_guard)
""")
src=src.replace("i in draft or i in approach)", "i in draft or i in approach or i in ports_guard)")
ns=dict(__file__=str(base),sys=sys,json=json);exec(compile(src,str(base),'exec'),ns)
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
g['save'](P/'R249-zengcheng-boluo-shared-route.json',dict(graph=g['graph_sig'](),isolated_only=True,formal_writes=0,lead_pins=ns['side_edges'],rows=rows))
