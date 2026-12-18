"""Conservative lower bound over the zero-covered patterns plus the observed partially covered subset."""
import collections as C,json,runpy,csv,sys
from functools import lru_cache
from pathlib import Path
P=Path(__file__).resolve().parent if __file__!='<stdin>' else Path.cwd()
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
def J(f):return json.loads((P/f).read_text('utf-8-sig'))
D=J('R230-zero-pattern-inventory.json');Z=J('R231-zero-pattern-ranked.json')
assert D['summary']==Z['source_summary']
B=g['opened'](g['BASE'])
nodes=J('R204-cross-date-repair-index.json')
assert nodes['summary']['graph']==D['graph']==g['graph_sig']()
def archive_shape(R):
 s=R['clocks']
 # Original source key includes stop sequence, so normalize it to exact version of the census key.
 return R['reported'],[t[1:] for t in s]
@lru_cache(None)
def valid_family(key):
 R=nodes['records'][key]; c,st=archive_shape(R)
 prev=g['run'](B,R['r'])
 if prev is None or prev[1]!=c or [list(x[1:]) for x in g['calls'](B,R['r'])]!=st:return None
 if prev[7]:return None  # 12/03 prior defect has a current reference, so don't count it as an active witness
 fam=[]
 for d,ri,state,_ in R['date_index']:
  if state!='same_stations_and_clock':continue
  current=g['run'](B,ri)
  if not current or current[0]!=d or current[1]!=c or not current[7]:continue
  if [list(x[1:]) for x in g['calls'](B,ri)]!=st:continue
  fam.append([d,ri])
 return (c,st,R['r'],fam) if fam else None
G={tuple(v['nodes']):v for v in nodes['rank']}
ix={v['root_id']:v for v in Z['physical_ranked_confirmed_zero_date']}
def name(x): return x.split(':',1)[-1]
final=[];found=set()
for key,q in ix.items():
 tags=tuple(key.split(':',1)[1].split(','))
 P0={}
 for t in G[tags]['source_trip_keys']:
  rec=valid_family(t)
  if not rec:continue
  co,ss,old,fam=rec
  key_=g['h']([co,ss])
  if key_ in D['patterns']:continue # disjoint from zero-date bucket by observed current readback.
  P0[key_]=dict(pattern=key_,sample=co,unresolved_day_run=old,other_days_have_reference=fam)
 found.update(P0)
 low=len(P0)+len(q['member_patterns'])
 s=dict(q,partial_evidenced=list(P0.values()),partial_count=len(P0),known_active_lower_bound=low)
 final.append(s)
final.sort(key=lambda v:(-v['known_active_lower_bound'],-len(v['verified_single_root']),v['root_id']))
for x in final[:15]:
 print(x['title'],x['root_id'],len(x['member_patterns']),x['partial_count'],x['known_active_lower_bound'],[(n['lon'],n['lat']) for n in x['nodes']],flush=True)
print('unique partial evidenced',len(found),flush=True)
if '--save' in sys.argv:
 (P/'R232-known-physical-roots-both-coverage-tiers.json').write_text(g['js'](dict(census=D['summary'],scope='Lower bound only; active archived defect checked on 12/03 and at least one same-clock later/current dated ref for partial patterns.',unique_partial_evidenced=len(found),roots=final))+'\n',encoding='utf8')
 with (P/'RailScope-known-physical-root-priority.csv').open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.writer(f);w.writerow(['优先级','物理卡点','OSM与RS节点','已知影响下限','无日期参考方案','部分覆盖但12/03仍缺','已验证只修这处即可过','原始归档','继承验证','示例（12月3日）','RS操作'])
  for i,v in enumerate(final,1):
   w.writerow([i,v['title'],g['js'](v['nodes']),v['known_active_lower_bound'],len(v['member_patterns']),v['partial_count'],len(v['verified_single_root']),len(v.get('original_capture_patterns',[])),len(v.get('dependent_exact_patterns',[])),g['js'](v.get('example_1203_runs',[])),v['for_ui']])
