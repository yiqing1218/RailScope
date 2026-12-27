"""Read-only denominators: distinct observed schedule/route variants, not date copies."""
import collections,hashlib,itertools,json,re
from pathlib import Path
P=Path(__file__).resolve().parent
exec((P.parent/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
def h(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def period(d):return 'pre1228' if d<'2026-12-28' else 'post1228'
with opened(BASE) as b:
 corr={}
 for cid,label,data in b.execute('select id,source,edges from corridor'):
  # Different copied corridor IDs carrying the same exact directed path are one route variant.
  path=[]
  for e,d,a,z in json.loads(data):
   a,z=round(a,8),round(z,8)
   if a==z:continue
   if path and path[-1][:2]==(e,d) and path[-1][3]==a:path[-1]=(e,d,path[-1][2],z)
   else:path.append((e,d,a,z))
  corr[cid]=(h(path) if path else None, '\u6a21\u62df' in label or 'simulation' in label.lower())
 sims={r for r, in b.execute("""select run from reference_route_recovery where lower(strategy) like '%simulat%'
  or json_extract(evidence,'$.model') in ('simulation_reference','simulation')""")}
 table=dict()
 days=collections.defaultdict(lambda:[0,0])
 train=collections.defaultdict(set)
 for r,d,code,src,C in b.execute("select id,day,code,source,corridor from run where record='dated_plan'"):
  p=period(d); days[d][0]+=1;days[d][1]+=bool(C)
  m=re.fullmatch(r'GTFS:\d{8}:(.+)',r)
  stable=('gtfs',m[1]) if m else ('non_gtfs',code)
  table[r]=(p,code,stable,d,C)
  train[p].add((stable,code))
 kinds=collections.defaultdict(lambda:dict(all=set(),known=set(),reference=set(),active=set(),miss=0,n=0))
 calls=b.execute("""select s.run,s.seq,s.station,s.code,s.arrival,s.departure from stop s
    join run r on r.id=s.run where r.record='dated_plan' order by s.run,s.seq""")
 records=set()
 for r,g in itertools.groupby(calls,key=lambda z:z[0]):
  p,code,key,d,C=table[r];records.add(r)
  variant=h([v[1:] for v in g]);row=kinds[(p,code,key,variant)]
  row['n']+=1;row['active'].add(d)
  if C and C in corr and corr[C][0]:
   k,sim=corr[C];row['known'].add(k)
   if not sim and r not in sims:row['reference'].add(k)
  else:row['miss']+=1
 for r in table.keys()-records:
  p,code,key,d,C=table[r]
  bucket=kinds[(p,code,key,'missing_source_stop_list')]
  bucket['n']+=1;bucket['active'].add(d);bucket['miss']+=1
 totals=collections.defaultdict(collections.Counter)
 for (p,_c,_k,_f),v in kinds.items():
  s=totals[p]; s['schedule_variants']+=1;s['dated_runs']+=v['n']
  s['schedule_variants_seen_multiple_days']+=len(v['active'])>1
  s['route_variant_denominator_minimum']+=max(1,len(v['known']))
  s['route_variants_with_any_reference']+=len(v['known'])
  s['route_variants_with_non_simulation_reference']+=len(v['reference'])
  s['schedule_variants_no_route_bound']+=not v['known']
  s['schedule_variants_with_dates_still_unbound']+=v['miss']>0
  s['dates_still_unbound']+=v['miss']
  s['schedule_variants_multiple_routes']+=len(v['known'])>1
 for p,s in totals.items():s['distinct_service_keys']=len(train[p])
 result=dict(metric='known source variants; unobserved schedules/routes are not inferred',
   denominator='per timetable period and source trip key + displayed number + ordered full source stop list and arrival/departure times; split by each known directed alignment, or one pending if no alignment observed for that schedule',
   off_day_counts='only observed planned dates; absent is not asserted as cancellations where the feed is partial',
   by_period={p:dict(s) for p,s in sorted(totals.items())},daily=sorted(days.items()))
 (P/'dated-coverage-denominator.json').write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
 print(json.dumps(result['by_period'],ensure_ascii=False),flush=True)
