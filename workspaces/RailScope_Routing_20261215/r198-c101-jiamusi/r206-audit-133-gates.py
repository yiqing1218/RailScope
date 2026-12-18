"""Check every archived 12/03 train in the 133-train 3-node cluster, without claiming pending writes."""
import collections,itertools,json,runpy
from pathlib import Path
P=Path(__file__).resolve().parent;g=runpy.run_path(str(P/'apply-dated-reuse.py'))
b=g['opened'](g['BASE']);m=g['opened'](g['CAN']);c=g['Scoped'](m,b,())
src=json.loads((P/'R204-cross-date-repair-index.json').read_text('utf8'))
G=next(x for x in src['rank'] if 'osm:node:13751859398' in x['nodes'])
assert len(G['source_trip_keys'])==133 and src['summary']['graph']==g['graph_sig']()
def data(id):
 v=g['one'](m,'select source_ref,class,status from entity where id=?',(id,))
 return v or ('absent','absent','absent')
passes=set()
for fn in ('r205-formal-g6567-g6553-v3/readback.json','r206-formal-guangshen-batch/readback.json'):
 if (P/fn).is_file():
  v=json.loads((P/fn).read_text('utf8'))
  if 'runs' in v:passes.update(v['runs'])
  else:
   h=json.loads((P/fn).with_name('rollback.json').read_text('utf8'))
   passes.update(x['new'][0] for x in h['runs'])
rank=collections.defaultdict(set);out=[]
for key in G['source_trip_keys']:
 r='GTFS:20261203:'+key
 v=g['run'](b,r); assert v
 ss=g['calls'](b,r)
 L=b.execute("""select distinct q.start,q.end,l.origin,l.destination,l.edges from quarantine_crossing_motion_v1 q
      join leg l on l.id=q.leg where q.run=? and q.stationary=0 order by q.start,q.end""",(r,)).fetchall()
 assert len(L)==len(ss)-1
 issues=[]
 flat=[]
 for i,(t,z,a,b0,E) in enumerate(L):
  assert (a,b0,t,z)==(ss[i][1],ss[i+1][1],ss[i][4],ss[i+1][3])
  for e,d,f,h in json.loads(E):
   if abs(f-h)>1e-8:flat.append((i,(e,d,f,h)))
 seen=set();last=None
 def emit(i,what,left,right=None):
  E=data(left); B=data(right) if right else None
  p=[what,E[0],B[0] if B else None]
  issues.append(dict(index=i,station_pair=[ss[i][1],ss[i+1][1]],gate=p))
  if not (v[7] and r in passes):rank[tuple(p)].add(r)
 for i,(e,d,a,z) in flat:
  q=(e,d,a,z);why=c.edge(e)
  if why:emit(i,why,e)
  elif not c.graph.edges[e][4 if d else 5]:emit(i,'direction',e)
  elif last is not None and last[0] in c.graph.edges and not c.search.compatible(last,q):
   emit(i,'joining_or_turn',last[0],e)
  elif q[:2] in seen and (last is None or last[:2]!=q[:2]):emit(i,'repeated_same_directed_edge',e)
  seen.add(q[:2]);last=q
 out.append(dict(run=r,code=v[1],day=v[0],formal_status='readback_passed' if v[7] and r in passes else 'awaiting_native_or_other_formal_check' if v[7] else 'unbound',issues=issues,samples_date_index=src['records'][key]['date_index']))
summary=dict(formal_readback=sum(v['formal_status']=='readback_passed' for v in out),formal_pending=sum(v['formal_status']=='awaiting_native_or_other_formal_check' for v in out),unbound=sum(v['formal_status']=='unbound' for v in out),cohort=len(out))
tops=[(k,len(r),sorted(r)[:6]) for k,r in sorted(rank.items(),key=lambda x:(-len(x[1]),str(x[0])))[:28]]
with (P/'R206-133-individual-gates.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(summary=summary,rank=tops,rows=out))+'\n')
print(g['js'](dict(summary=summary,rank=tops[:16])),flush=True)
