"""Apply exact protected station throat choices to 13 archived trains in isolation."""
from pathlib import Path
P=Path(__file__).resolve().parent
src=P/'r249-zengcheng-boluo-shared-route.py'
ns=dict(__file__=str(src));exec(compile(src.read_text('utf-8-sig').split('links=functools.cache')[0],str(src),'exec'),ns)
g,c,K,b,ports,site=map(ns.get,('g','c','K','b','ports','ns'))
D=g['rd'](P/'R206-133-individual-gates.json')
F=g['rd'](P/'R249-zengcheng-boluo-shared-route.json')
guard=set(site['draft'])|site['approach']|site['ports_guard']
assert F['graph']==g['graph_sig']() and F['isolated_only']
m,b,gs,tags=map(site.get,('m','b','gs','tags'))
from directed_port_witnesses import directed_port_witnesses as follow
from frontier_exact import contact
import collections,functools,itertools,json
links=functools.cache(site['links']);rows=[]
for q in F['rows']:
 a,x,z=q['chain']; left,right=links(a,x),links(x,z)
 joined=[]
 for f,t,met,L in left:
  for u,v,ms,R in right:
   if t==u and c.search.validate([L,R]):joined.append(dict(edges=[L,R]))
 assert len(joined)==q['joint']
 rows.append(dict(chain=q['chain'],joined=joined))
F=dict(F,rows=rows)
basis=P/'r222-xintang-22-same-berth-splice.py'
s=basis.read_text('utf-8-sig').split('def prm(L,arr):',1)[1]
s=s.replace("role in ('yard','siding','crossover')","role in ('yard','siding','crossover','spur')")
s=s.replace("role not in ('yard','siding','crossover')","role not in ('yard','siding','crossover','spur')")
s=s.replace("assert expected==22,expected","assert expected==13,expected").replace("R222-xintang-22-same-berth-splice.json","R249-zengcheng-boluo-13-splice.json")
exec(compile('def prm(L,arr):'+s,str(basis),'exec'))
