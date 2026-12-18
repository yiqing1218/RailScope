"""Join all 306 original funnel rows to the latest authoritative run bindings and exact repair evidence."""
import collections,csv,hashlib,json,runpy,itertools,argparse
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'));b=g['opened'](g['BASE'])
from frontier_exact import sources
M=g['opened'](g['CAN']); C=g['Scoped'](M,b,()); gs,_=sources(M)
read=lambda p:g['rd'](P/p)
base=next(P.glob('*061128.csv'))
matrix=list(csv.reader(base.open(encoding='utf-8-sig',newline='')))
assert len(matrix)==307 and len({x[5] for x in matrix[1:]})==306
x38={x['run']:x for x in read('R206-133-individual-gates.json')['rows']}
x22={x['run']:x for x in read('R222-xintang-22-same-berth-splice.json')['rows']}
z51={x['run']:x for x in read('R223-zhengzhou-51.json')['rows']}
b48={x['run']:x for x in read('R225-beijing-west-48-coverage.json')['rows']}
gzq69={x['run']:x for x in read('R207-guangzhou-east-throat-69.json')['rows']}
gzq2={x['id']:x for x in read('R207-guangzhou-east-full-terminal-v2.json')['rows']}
hbb={y['run']:x for x in read('R222-harbin-throat-coverage.json')['rows'].values() for y in x['dated']}
def hashfile(p):return hashlib.sha256((P/p).read_bytes()).hexdigest()
def rowsg339():
 reports=[]
 x=P/'r229-g339-preview-verified'
 native=read('r229-g339-preview-verified/native-verified.json')
 assert native==dict(cases=2,verified_frames=34,wrong_day_checks=34)
 test=g['opened'](x/'research.sqlite')
 for row in read('r229-g339-preview-verified/cases.json'):
  rid=row['run']; actual=g['run'](b,rid)
  assert actual[1]=='G339' and actual[0]==row['day'] and actual[7] is None
  ss=g['calls'](b,rid);assert [list(q[1:]) for q in ss]==row['stops'] and all(row['contacts'])
  part=json.loads(test.execute('select parts from corridor where id=?',(row['corridor'],)).fetchone()[0])
  L=[json.loads(test.execute('select edges from leg where id=?',(j,)).fetchone()[0]) for j in part]
  assert all(C.edge(e) is None for A in L for e,*_ in A) and C.search.validate(L)
  gates=[]; lower=[]
  prev=None
  for j,p in enumerate(L):
   sec=0
   for e,d,f,z in p:
    cl,stage,source_ref,raw=M.execute('select e.class,e.status,e.source_ref,s.tags from entity e join source_object s on e.source_ref=s.ref where e.id=?',(e,)).fetchone()
    assert cl not in ('yard','unknown') and stage=='operating'
    obj=json.loads(raw);n=C.graph.edges[e];assert (z>f)==d and n[4 if d else 5]
    val=obj.get('maxspeed:forward' if d else 'maxspeed:backward',obj.get('maxspeed'))
    known=int(val) if str(val).isdigit() and int(val)>0 else None
    cap=min(known or (200 if cl=='high_speed' else 120),60 if cl in ('siding','crossover') else 350)
    sec+=3.6*n[2]*abs(z-f)/cap
    if prev and prev[0]!=e:
     old,od,ow=prev; info=C.graph.edges[old]; node=info[1 if od else 0]
     assert node==n[0 if d else 1]
     source,t=M.execute('select n.source_ref,s.tags from node n join source_object s on n.source_ref=s.ref where n.id=?',(node,)).fetchone()
     t=json.loads(t)
     deg=M.execute("select count(*) from edge a cross join entity e on e.id=a.id where (a.from_node=?1 or a.to_node=?1) and e.kind='rail' and e.status='operating'",(node,)).fetchone()[0]
     if t.get('railway')=='railway_crossing' or (deg>2 and t.get('railway')!='switch' and ow!=source_ref):
      kind='same_way_through' if ow==source_ref else 'undocumented_split'
      gates.append(dict(id=node,source=source,kind=kind,incoming=[old,od,ow],outgoing=[e,d,source_ref],degree=deg))
    prev=(e,d,source_ref)
   limit=ss[j+1][3]-ss[j][4]
   assert sec<limit
   lower.append([round(sec,2),limit])
  assert collections.Counter(z['kind'] for z in gates)=={'same_way_through':3,'undocumented_split':2}
  reports.append(dict(run=rid,day=row['day'],sequence_sha=g['h'](ss),leg_sequence_sha=g['h'](L),
                      preview_corridor=row['corridor'],timing=lower,source_gates=gates,formal_corridor=actual[7]))
 return reports
g339=rowsg339()
r301=read('R226-g301-formal-parity.json')
rows=[]; ext={}
for v in matrix[1:]:
 code,day,cohort,former_display,former_reason,rid,former_corridor=v
 actual=g['run'](b,rid);assert actual and actual[:2]==(day,code)
 if actual[7]:
  state,details,source='already_formal_live',[actual[7]],'live'
 else:
  state,details,source='no_complete_repaired_alignment',[],'live'
  if rid in x38:
   q=x38[rid];state='shared_route_faults_pending'; details=[x['gate'] for x in q['issues'][:8]];source='R206-133-individual-gates.json'
  if rid in gzq69:
   q=gzq69[rid];state='guangzhou_throat_and_other_legs'; details=[q['status'],q['blocked'],q['contact_holds']];source='R207-guangzhou-east-throat-69.json'
  if rid in gzq2:
   q=gzq2[rid];state='whole_run_not_reproved';details=[q['status'],q['frontier']];source='R207-guangzhou-east-full-terminal-v2.json'
   if q.get('paths') and all(q.get('contacts',[])):
    state='needs_full_current_replay_and_formal_readback';details=[q['status'],q.get('total')]
  if rid in x22:
   q=x22[rid]; a=q['best'];source='R222-xintang-22-same-berth-splice.json'
   state='xintang_local_only' if not a else 'requires_guarded_xintang_infrastructure_and_other_boarding'
   details=[q['chain'],q['counts'],a['hold_faces'] if a else [],a['bad_time'] if a else []]
  if rid in z51:
   q=z51[rid];source='R223-zhengzhou-51.json'
   needs=[r['station'] for r in q['whole_gates'] if not r['contact']]
   state='zhengzhou_whole_other_boarding' if q['whole_topology'] and needs else 'zhengzhou_local_or_other_legs'
   details=[q['still_broken_legs'],needs,q['local_count']]
  if rid in hbb:
   q=hbb[rid];a=q['selected'];source='R222-harbin-throat-coverage.json'
   state='harbin_whole_other_boarding' if a and a['strict_whole'] else 'harbin_local_or_other_legs'
   details=[q['options'],bool(a and a['strict_whole']),a['other_blocked'] if a else [],'same-throat opposite track requires verified shared approach']
  if rid in b48:
   q=b48[rid]; source='R225-beijing-west-48-coverage.json';state='beijing_west_still_has_other_legs_or_boarding';details=[q['status'],q['replacement_ids']]
  if code=='G301':
   state='requires_yard_reclassification_and_formal_junction_parity';source='R226-g301-formal-parity.json'
   details=[6,dict(collections.Counter(z['reason'] for z in r301['strict_gate_candidates']))]
  if code=='G339':
   state='top_priority_pending_exact_formal_junction_parity'
   source='r229-g339-preview-verified/receipt.json'
   details=[3,2,g339[0]['timing'],'both native case receipts; no current editor parity authorization for these exact gates']
 rows.append(dict(run=rid,code=code,day=day,original_group=cohort,readback_corridor=actual[7],state=state,readback_reason=actual[8],source=source,details=details))
order=['top_priority_pending_exact_formal_junction_parity','needs_full_current_replay_and_formal_readback','requires_yard_reclassification_and_formal_junction_parity','requires_guarded_xintang_infrastructure_and_other_boarding','harbin_whole_other_boarding','zhengzhou_whole_other_boarding']
rows.sort(key=lambda q:(order.index(q['state']) if q['state'] in order else len(order)+(q['state']=='already_formal_live'),q['code'],q['run']))
summary=dict(scope=len(rows),already_formal=sum(bool(x['readback_corridor']) for x in rows),unbound=sum(not x['readback_corridor'] for x in rows),fully_ready_without_disputed_geometry=0,state_counts=dict(collections.Counter(q['state'] for q in rows)))
assert summary['scope']==summary['already_formal']+summary['unbound']
report=dict(graph=g['graph_sig'](),formal_writes=0,summary=summary,sorted_readback=rows,top_ready_after_parity=g339,input_receipt_digests={f:hashfile(f) for f in ['r229-g339-preview-verified/receipt.json','r229-g339-preview-verified/native-verified.json','R226-g301-formal-parity.json','R222-xintang-22-same-berth-splice.json','R222-harbin-throat-coverage.json','R223-zhengzhou-51.json','R207-guangzhou-east-full-terminal-v2.json']})
with (P/'R232-five-cohorts-formal-eligibility.json').open('x',encoding='utf8') as f:f.write(g['js'](report)+'\n')
print(g['js'](summary))
