"""Locate where directed connectivity actually stops on either side of Xintang's Guangshan field."""
import collections,math
from pathlib import Path
p=Path(__file__).resolve().parent
seed=(p/'r222-xintang-guangshan-field-local.py').read_text('utf8').split('rank=[]')[0]
ns={'__file__':str(p/'r222-xintang-guangshan-field-local.py')}
exec(compile(seed,ns['__file__'],'exec'),ns)
c,K,m,gs,ports=map(ns.get,('c','K','m','gs','ports'))
def discover(port):
 e,d,f=port; start=(K[e][int(d)],e,d); todo=collections.deque([start]); seen={start}; blockers=collections.Counter()
 while todo:
  n,prev,sd=todo.popleft()
  for z,q,di in c.graph.adjacency[n]:
   if q not in K:
    blockers[(gs(q)[0],c.graph.edges[q][3])]+=1; continue
   if not c.search.turn(n,(prev,sd),(q,di)):
    if q!=prev:blockers[(gs(q)[0],'turn')]+=1
    continue
   w=(z,q,di)
   if w not in seen: seen.add(w); todo.append(w)
 if len(seen)<8:
  for n,e,d in sorted(seen):
   print('WEST FRONTIER',c.graph.nodes[n],gs(e)[0],d, list(m.execute('select x.id,x.class,x.status,x.source_ref from edge t join entity x using(id) where t.from_node=?1 or t.to_node=?1',[n])),flush=True)
 pts=[c.graph.nodes[n] for n,e,d in seen]
 return [len(seen),[round(min(q[0] for q in pts),4),round(max(q[0] for q in pts),4)],blockers.most_common(5)]
for q,faces in ports('XWQ').items():
 print(q,faces,discover(q),flush=True)
