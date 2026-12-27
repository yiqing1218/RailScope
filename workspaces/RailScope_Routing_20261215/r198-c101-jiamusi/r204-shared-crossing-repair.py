"""Retest archived Guangzhou crossing holds once per distinct ordered directed route."""
import collections,itertools,json,runpy,sys
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources,contact,travel,dp,canon
from functools import lru_cache
b=g['opened'](g['BASE']); m=g['opened'](g['CAN']); c=g['Scoped'](m,b,())
gs,_=sources(m)
group=collections.defaultdict(set)
rows={}
for name in ('formal-1203-crossing-quarantine.json','formal-1203-crossing-quarantine-dependent.json'):
 data=json.loads((P/name).read_text('utf8'))
 assert data['graph']==g['graph_sig']()
 for a in data['runs']:
  rows[a['run']]=a
  for n,*_ in a['proof']:group[n].add(a['run'])
focus=('13748926035','13748926037','13751859398','13748926176')
rr=set().union(*(group['osm:node:'+x] for x in focus))
@lru_cache(None)
def proof(s,e,a):return contact(m,gs,s,e,a)
@lru_cache(None)
def load(id):
 r=g['one'](b,'select origin,destination,edges from leg where id=?',(id,))
 return (r[0],r[1],tuple(tuple(x) for x in json.loads(r[2]) if abs(x[2]-x[3])>1e-8))
@lru_cache(None)
def evaluate(id,profile):
 a,z,L=load(id)
 if not L:return ('empty',None)
 E={x[0] for x in L}
 # Allow only already operating, passenger-compatible yard rail when documented as
 # such in current graph, never a blanket override for candidate paths.
 for e in E:
  if c.edge(e):return ('edge_class_or_lifecycle',None)
 K=c.search.validate([L])
 if not K:return ('not_directed_continuous',None)
 if not proof(a,K[0][0],K[0][2])['positive'] or not proof(z,K[-1][0],K[-1][3])['positive']:return ('passenger_contact_unproved',None)
 return ('passed', (tuple(K),travel(c,K,profile)))
@lru_cache(None)
def pairs(a,z,profile):
 out=[]; bad=collections.Counter()
 for id, in b.execute('select id from leg where origin=? and destination=?',(a,z)):
  status,v=evaluate(id,profile)
  bad[status]+=1
  if v:out.append((id,*v))
 return out,dict(bad)
report=[]; grouped={}; pair_results=collections.defaultdict(lambda:dict(runs=set(),reasons=collections.Counter(),witness_count=0))
for r in sorted(rr):
 v=g['run'](b,r); ss=g['calls'](b,r)
 ls=b.execute('select distinct start,end,leg from quarantine_crossing_motion_v1 where run=? and stationary=0 order by start,end',(r,)).fetchall()
 if len(ls)!=len(ss)-1 or len(ls)<1:continue
 signature=g['h']([r.split(':',2)[-1],[s[1] for s in ss], [canon(load(i)[2]) for _,__,i in ls]])
 if signature not in grouped:grouped[signature]=[]
 grouped[signature].append(r)
 part=[]; proof_status=[]; opts=[];holds=[]
 for i,((u,t,j),(a,z)) in enumerate(zip(ls,itertools.pairwise(ss))):
  assert (u,t)==(a[4],z[3])
  _,__,L=load(j)
  for E in {x[0] for x in L}:c.edge(E)
  status='original_valid' if c.search.validate([L]) else 'original_directed_fail'
  if status=='original_valid':
   part.append([L]); proof_status.append([i,status]);continue
  p,st=pairs(a[1],z[1],v[1][0])
  stock=[K for id,K,sec in p if 0<sec<=t-u]
  stock=list(dict.fromkeys(stock))
  pairrec=pair_results[(a[1],z[1])]
  pairrec['runs'].add(r);pairrec['reasons'].update(st);pairrec['witness_count']=max(pairrec['witness_count'],len(stock))
  part.append(stock);proof_status.append([i,status,a[1],z[1],len(stock),st])
  if not stock:holds.append(i)
  else:opts.append(i)
 result={'status':'missing_legs'} if holds else dp(part,c.search.compatible,lambda i,p:0)
 K=result.get('paths',())
 if K and not c.search.validate(K):
  result={'status':'whole_route_rejected'};K=()
 potential_contacts=[]
 if K:
  clips=[(L[0][0],L[0][2]) for L in K]+[(K[-1][-1][0],K[-1][-1][3])]
  potential_contacts=[bool(proof(k[1],*p)['positive']) for k,p in zip(ss,clips)]
 # Even exact witnesses stay candidates: a common repaired path needs scope proof.
 report.append(dict(run=r,code=v[1],day=v[0],route_key=signature,stage=result['status'],candidates=result.get('total',0),hold_indexes=holds,changed_or_possible_indexes=opts,checks=proof_status,contacts=potential_contacts,representative=K))
 print(v[1],result['status'],len(holds),len(opts),flush=True)
names=lambda v:g['one'](b,'select name from station where id=?',(v,))[0]
rank=[{'station_ids':p,'names':[names(x) for x in p],'affected_routes':len(v['runs']),'examples':[rows[x]['code'] for x in sorted(v['runs'])[:5]],'strict_positive_options_max':v['witness_count']} for p,v in sorted(pair_results.items(),key=lambda kv:-len(kv[1]['runs']))]
db_totals=[x for x in g['counts'](b) if x[0] in ('2026-12-03','2026-12-16','2026-12-18')]
summary=dict(graph=g['graph_sig'](),root_groups=[dict(node=k,affected_reference_runs=len(v),examples=[rows[x]['code'] for x in sorted(v)[:6]]) for k,v in sorted(group.items(),key=lambda kv:-len(kv[1]))],group_overlap=len(rr),distinct_routes=len(grouped),group_status=dict(collections.Counter(x['stage'] for x in report)),complete_candidates_with_all_contacts=sum(bool(x['contacts']) and all(x['contacts']) for x in report),station_pairs=rank,base=db_totals)
with (P/'R204-crossing-repair-queue.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(summary=summary,rows=report))+'\n')
print(g['js']({**summary,'root_groups':summary['root_groups'][:10],'station_pairs':rank[:12]}),flush=True)
