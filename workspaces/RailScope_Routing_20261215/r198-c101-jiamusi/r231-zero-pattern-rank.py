"""Rank root causes over the exact zero-reference cohort; direct-proof figures are fail closed."""
import collections as C,csv,json,sqlite3,runpy,sys
from pathlib import Path
P=Path(__file__).resolve().parent if __file__!='<stdin>' else Path.cwd()
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
def J(x):return json.loads((P/x).read_text('utf-8-sig'))
doc=J('R230-zero-pattern-inventory.json')
graph=g['graph_sig'](); assert graph==doc['graph']
inventory=doc['patterns']
rid2={r:k for k,a in inventory.items() for r in a['runs']}
uq={}; matched=C.Counter()
def root(k,title,kind='station/period observation',opening=''):
 if k not in uq:uq[k]=dict(root_id=k,title=title,kind=kind,for_ui=opening,member_patterns=set(),only_detected_patterns=set(),supplementary_requirements_patterns=set(),clear_topology_patterns=set(),local_bypass_patterns=set(),all_platform_and_clock_native=set(),no_override_preflight=set(),
  verified_single_root=set(),known_dates=set(),artifacts=set())
 return uq[k]
def add(r,k,label=None,artifact=''):
 p=rid2.get(r)
 if p is None:return
 x=uq[k]; x['member_patterns'].add(p)
 if label:x[label].add(p)
 if artifact:x['artifacts'].add(artifact)
 return p
B=g['opened'](g['BASE']);
if not B.in_transaction:B.execute('begin')
G=g['opened'](g['CAN'])
names={i:n for i,n in B.execute('select id,name from station')}
labels={
 'missing_catalog':'缺共享区间候选','all_catalog_candidates_rejected':'档案区间候选均未通过',
 'invalid_station_join':'同站到发口不接','joint_chain_incompatibility':'全程端口组合不接',
 'travel_time_lower_bound':'档案径路超原时刻','station_join_requires_time_rejected_variant':'接续只靠超时走法'}
def name(x):return names.get(x,x)
def gate_dim(v):
 q=v.get('triplet') or v.get('pair') or [v.get('station','?')]
 q=[str(x) for x in q]
 k='audit:'+v['kind']+':'+'>'.join(q)
 root(k,' → '.join(name(x) for x in q)+'｜'+labels.get(v['kind'],v['kind']),opening='车次详情→问题行；核对来向/去向和原始证据。')
 return k
raw=P.parents[2]/'data'/'logs'/'audit'/'05-20-ordered-workbench'/'20261217-gate-batch'/'national-1784-all-gates-v3'/'run-evidence.jsonl'
audited=set()
for l in raw.open(encoding='utf8'):
 v=json.loads(l);r=v['run'];p=rid2.get(r)
 if p is None:continue
 a=inventory[p];audited.add(p)
 rows=v.get('all_gates',[]); keys={gate_dim(x) for x in rows}
 notes=v.get('timetable_notes',[]); no_eval=v.get('not_evaluable',[])
 t=bool(v.get('search_truncated'))
 for k in keys:
  add(r,k,('only_detected_patterns' if len(keys)==1 and not (notes or no_eval or t) else 'supplementary_requirements_patterns'),raw.name)
 a['historical_gates'].append({'run':r,'root_ids':sorted(keys),'gate_count':len(rows),'unevaluated_count':len(no_eval),'truncated':t,
   'red_rows':[dict(seq=x.get('index'),station=x.get('station'),type=x.get('kind'),span=x.get('triplet') or x.get('pair'),source=x.get('evidence',{}).get('blocking_examples')) for x in rows],
   'timetable_notes':notes})
matched['exact_historical_gate_audit']=len(audited)
ix=J('R204-cross-date-repair-index.json')
assert ix['summary']['graph']==graph
names5={
 '13748926035':'广州东↔新塘','13748926176':'广州东站西侧（广州站方向）','8181494860':'郑州枢纽','7785605251':'北京西南咽喉','9808277555':'哈尔滨站西侧咽喉 A','9808277553':'哈尔滨站西侧咽喉 B','13748926174':'广州东站西侧并列渡轨区','13423401316':'广州站西侧咽喉','13637941667':'深圳东→深圳站场'}
def group_name(ns):
 return next((n for x,n in names5.items() if any(v.endswith(':'+x) for v in ns)),'已证实误接节点')
by_node={}
base_archive={x['run']:x for x in J('formal-1203-crossing-quarantine.json')['runs']}
dependent_archive={x['run']:x for x in J('formal-1203-crossing-quarantine-dependent.json')['runs'] if x['run'].startswith('GTFS:20261203:')}
assert not(base_archive.keys()&dependent_archive.keys())
for A in ix['rank']:
 ns=A['nodes']; k='quarantine:'+','.join(ns)
 root(k,group_name(ns)+'｜禁止在平交转轨','physical root confirmed',opening='车次详情→通道红行→展开枢纽；显示进出有向股道和真实渡线，保留非故障区间。')
 for n in ns:by_node[n]=k
 uq[k]['nodes']=[dict(osm=n,rs_id=a,lon=x,lat=y) for n in ns for a,x,y in G.execute("select id,longitude,latitude from node where source_ref=? and network='rail'",(n,))]
 uq[k]['legacy_1203_affected']=A['proven_wrong_1203_records']
 uq[k]['original_capture_patterns']=set()
 uq[k]['dependent_exact_patterns']=set()
 uq[k]['example_1203_runs']=[]
 for v in uq[k]['nodes']:
  v['source_ways']=[ref for ref, in G.execute('select distinct e.source_ref from edge ed join entity e on e.id=ed.id where ed.from_node=? or ed.to_node=?',(v['rs_id'],v['rs_id']))]
  v['map']='https://www.openstreetmap.org/node/'+v['osm'].rsplit(':',1)[1]
 for t in A['source_trip_keys']:
  src=ix['records'][t]; r=src['r']
  if r not in rid2:continue
  p=add(r,k,'supplementary_requirements_patterns','R204-cross-date-repair-index.json')
  ref='original_capture_patterns' if r in base_archive else 'dependent_exact_patterns'
  uq[k][ref].add(p)
  if len(uq[k]['example_1203_runs'])<6:uq[k]['example_1203_runs'].append([inventory[p]['code'],r])
  inventory[p]['proofs'].append(dict(root=k,stage='confirmed_legacy_false_turn_only',run=r,physical_nodes=ns,source_class=ref))
matched['quarantined_legacy_false_turn']=sum(any(v['stage']=='confirmed_legacy_false_turn_only' for v in a['proofs']) for a in inventory.values())
def attach(r,k,stage,file,labels=(),data=None):
 if r not in rid2:return
 p=add(r,k,artifact=file)
 a=inventory[p]
 a['proofs'].append(dict(root=k,stage=stage,run=r,extra=data))
 for v in labels:add(r,k,v,file)
# Rejoin reviewed family by exact dated run, not numeric code, pattern average, or timetable after 12/28.
for file in ('R223-zhengzhou-51.json','R225-beijing-west-48-coverage.json','R219-xinyang-coverage.json','R222-harbin-throat-coverage.json'):
 d=J(file);assert d['graph']==graph,(file,d['graph'])
 if file.startswith('R223'):
  k=by_node['osm:node:8181494860']
  for x in d['rows']:
   v=bool(x['whole_topology']); L=['local_bypass_patterns'] if x['local_count'] else []
   if v:L+=['clear_topology_patterns']
   extra={'stop_pass':sum(a['contact'] for a in x['whole_gates']),'stop_count':len(x['whole_gates']),
          'red_rows':[a['seq'] for a in x['whole_gates'] if not a['contact']],'affected':x['affected']}
   attach(x['run'],k,'whole_topology_no_stop_certification' if v else 'local_review',file,L,extra)
 elif file.startswith('R225'):
  k=by_node['osm:node:7785605251']
  for x in d['rows']:
   gates=['clear_topology_patterns'] if x['status']=='whole_course_strict' else []
   if x.get('physical_departure_repaired'):gates+=['local_bypass_patterns']
   attach(x['run'],k,x['status'],file,gates,{l:v for l,v in x.items() if l not in ('legs','path')})
 elif file.startswith('R219'):
  k='local:OYN:passenger_approach'
  root(k,'信阳东｜临台股道与到发接续','exact local passenger approach',opening='信阳东中间停站行，展开进站、停车和出站。')
  for x in d['rows']:
   state=x.get('result','local_review')
   good=state in ('passed','exact_donor_same_ports','sidecar_verified','whole_course_strict')
   attach(x['run'],k,state,file,['local_bypass_patterns'] if good else [],{a:x.get(a) for a in ('date','direction','arrive_port','depart_port','flags')})
 else:
  k=by_node['osm:node:9808277555']
  for key,x in d['rows'].items():
   for day in ('20261203',): # this file was built on the dated quarantine archive
    r=f'GTFS:{day}:{key}'
    s=x.get('selected')
    attach(r,k,'local_platform_contact_candidate' if s else 'local_review',file,['local_bypass_patterns'] if s else [],
     {'examined_options':x.get('options'), 'known_budget_stop':x.get('budget_limit_seen')})
# Native full-run fixture stages. Both require production preflight/authorization and technically distinct fixes.
for fixture_name,desc,preflight in [
 ('r229-g339-preview-verified','G339｜北京枢纽与郑州东接续组合',True),
 ('r218-g301-preview-verified','G301｜北京枢纽与信阳东/长沙南等临台进路组合',False)]:
 k='native-composite:'+fixture_name
 r=J(f'{fixture_name}/receipt.json');n=J(f'{fixture_name}/native-verified.json');cases=J(f'{fixture_name}/cases.json')
 assert r['graph']==graph and n['cases']==len(cases)
 assert n['verified_frames']>0 and n['wrong_day_checks']>0
 assert all(r['map_platform_witnesses'])
 assert bool(r['local_targeted_yard_roles'])!=preflight
 root(k,desc,'native fixture complete but multi-root',opening='按验收案例的运行日开车次详情，检查全部停点、时刻与正式图一致性。')
 for x in cases:
  ri=x['run'];p=rid2.get(ri)
  if p is None:continue
  assert x['stops']==inventory[p]['stops'],(ri,x['stops'],inventory[p]['stops'])
  attach(ri,k,'native_all_platform_and_clock_no_override' if preflight else 'native_all_platform_and_clock_local_role_override',f'{name}/native-verified.json',
    ['all_platform_and_clock_native']+(['no_override_preflight'] if preflight else []),{'tested_day':x['day'],'frames':n,'local_roles':r['local_targeted_yard_roles'],
      'changed_section_indices':r['changed_legs'],'simulation_only':r['simulation_only']})
  uq[k]['known_dates'].add(x['day'])
# Catalogue absence is a screen over every pattern and stop pair, never proof a physical connection is absent.
known={(a,z):tot for a,z,tot in B.execute('select origin,destination,count(*) from leg group by origin,destination')}
catalog_by_pattern=0
for p,a in inventory.items():
 ss=a['stops'];MISS=[]
 for j,(v,w) in enumerate(zip(ss,ss[1:])):
  pair=(v[0],w[0])
  if pair in known:continue
  MISS.append([j,*pair])
  k='catalog:'+'>'.join(pair)
  # Don't crowd the physical-root list with identical historical fallback records.
  root(k,name(pair[0])+' → '+name(pair[1])+'｜当前区间目录无候选','catalog gap only',opening='先用两站之间的有向端口重新求解，不能把没有旧档案当断轨。')['member_patterns'].add(p)
 a['catalog_gap_rows']=MISS
 if MISS:catalog_by_pattern+=1
 a['evaluation']='reviewed_specific_root' if a['proofs'] or a['historical_gates'] else 'catalog_only_no_root_proof'
metrics=['verified_single_root','all_platform_and_clock_native','no_override_preflight','clear_topology_patterns','local_bypass_patterns','only_detected_patterns','supplementary_requirements_patterns','member_patterns']
# Only evidence-confirmed unique roots enter direct count; a composite preflight is ranked separately.
V=[v for v in uq.values() if v['member_patterns']]
def order(v):
 return (int(v['kind']!='physical root confirmed'),-len(v['member_patterns']),-len(v['verified_single_root']),v['root_id'])
V.sort(key=order)
def ext(v):return {k:sorted(x) if isinstance(x,set) else x for k,x in v.items()}
def common(k):return len(set.union(set(),*(x[k] for x in V)))
rank={'source_summary':doc['summary'],'matched_exact_evidence':matched,
 'patterns_with_any_non_catalog_evidence':sum(a['evaluation']=='reviewed_specific_root' for a in inventory.values()),
 'patterns_only_catalog_screen':sum(a['evaluation']=='catalog_only_no_root_proof' for a in inventory.values()),
 'at_least_one_missing_catalog_pair':catalog_by_pattern,
 'direct_single_root_verified':common('verified_single_root'),
 'complete_native_fixture_patterns':common('all_platform_and_clock_native'),
 'no_override_composite_preflight':common('no_override_preflight'),
 'whole_topology_candidate_patterns':common('clear_topology_patterns'),
 'only_detected_but_not_proof':common('only_detected_patterns'),
 'physical_ranked_confirmed_zero_date':list(map(ext,[v for v in V if v['kind']=='physical root confirmed'])),
 'rank_note':'Primary ranks are confirmed shared physical roots ordered by affected unique zero-reference patterns. Shapes and clocks are exact, affected != direct clearance; scope is known errors, not all unmapped plans.',
 'ranked_tiers':list(map(ext,V))}
print(g['js']({k:v for k,v in rank.items() if k not in ('ranked_tiers','physical_ranked_confirmed_zero_date')}),flush=True)
for v in V[:25]:
 print(v['title'],*[len(v[k]) for k in metrics],flush=True)
if '--save' in sys.argv:
 (P/'R231-zero-pattern-ranked.json').write_text(g['js'](rank)+'\n',encoding='utf8')
 (P/'R231-zero-pattern-detail.json').write_text(g['js'](dict(graph=graph,patterns=inventory))+'\n',encoding='utf8')
 with (P/'RailScope-4248-pattern-root-ranking.csv').open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.writer(f); w.writerow(['rank','root_id','root','direct_confirmed','no_override_composite_preflight','native_complete','whole_topology','local_repair','only_detected_not_guaranteed','requires_more_or_unknown','affected_patterns','dates_verified','stable_physical_nodes','base_capture_unique','exact_inherited_unique','example_1203_runs','RS_entry'])
  for i,v in enumerate(V,1):w.writerow([i,v['root_id'],v['title'],len(v['verified_single_root']),len(v['no_override_preflight']),len(v['all_platform_and_clock_native']),len(v['clear_topology_patterns']),len(v['local_bypass_patterns']),len(v['only_detected_patterns']),len(v['member_patterns']-v['verified_single_root']),len(v['member_patterns']),';'.join(sorted(v['known_dates'])),g['js'](v.get('nodes',[])),len(v.get('original_capture_patterns',[])),len(v.get('dependent_exact_patterns',[])),g['js'](v.get('example_1203_runs',[])),v['for_ui']])
 with (P/'RailScope-4248-pattern-inventory.csv').open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow(['pattern_sha256','train','start','end','days','runs','status','reason_counts','reviewed_roots','catalog_absent_rows','RS_representative'])
  for p,v in inventory.items():
   st=v['stops'];w.writerow([p,v['code'],name(st[0][0]),name(st[-1][0]),v['date_count'],v['run_count'],v['evaluation'],g['js'](v['database_reason_counts']),';'.join(sorted({d['root'] for d in v['proofs']}|{k for z in v['historical_gates'] for k in z['root_ids']})),len(v['catalog_gap_rows']),v['representatives']['first']])
