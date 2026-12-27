"""Read-only discovery of same-period, full-timetable-identical cross-date references."""
import collections,hashlib,json,re,sqlite3,sys
from pathlib import Path
P=Path(__file__).resolve().parent
exec((P.parent/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
SOURCE='plan:GTFS-PASSENGER'
PRE='plan:GTFS-PASSENGER:20261215:pre1228'
POST='plan:GTFS-PASSENGER:20261215:post1228-partial'
STRONG={'RailScope/OSM \u00b7 directed whole-run checks','RailScope/OSM \u00b7 evidence-backed rail class refresh; strict full-run validation'}
def h(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def eligible_label(label):
 return label.startswith('RailScope/OSM') and (label.endswith('directed whole-run checks') or label.endswith('evidence-backed rail class refresh; strict full-run validation'))
def partition(src,day):
 if src in (SOURCE,PRE) and day<'2026-12-28':return 'pre1228'
 if src==POST and day>='2026-12-28':return 'post1228'
def load_runs(b):
 excluded=set()
 excluded.update(x[0] for x in b.execute('select target_run from train_motion_reuse'))
 excluded.update(x[0] for x in b.execute("select run from reference_route_recovery rr where lower(rr.strategy) like '%simulat%' or lower(rr.strategy) like '%isolated%' or lower(rr.strategy) like '%counterfactual%' or json_extract(rr.evidence,'$.model') in ('simulation_reference','simulation')"))
 excluded.update(x[0] for x in b.execute('select representative_run from train_operating_instance i join train_identity_event e on e.instance_id=i.instance_id'))
 excluded.update(x[0] for x in b.execute("""select i.representative_run from train_operating_instance i join train_number_section n on n.instance_id=i.instance_id
  join run r on r.id=i.representative_run group by i.instance_id having count(*)<>1 or min(n.code)<>min(r.code)"""))
 labels={i:(v,s) for i,v,s in b.execute('select id,verification,source from corridor')}
 idx={}
 for r,day,code,src,co,reason,destination,origin in b.execute("select id,day,code,source,corridor,reason,destination,origin from run where record='dated_plan' and source in (?,?,?)",(SOURCE,PRE,POST)):
  p=partition(src,day)
  if r not in excluded and p and re.match(r'^GTFS:\d{8}:.+$',r):
   idx[r]=(p,r.split(':',2)[-1],code,origin,destination,day,src,co,reason)
 return idx,labels,excluded
if __name__=='__main__':
 with opened(BASE) as b:
  idx,labels,excluded=load_runs(b)
  mult=collections.defaultdict(list); count=collections.Counter()
  focus=b.execute("select day,count(*),count(corridor) from run where record='dated_plan' group by day").fetchall()
  q=b.execute("""select s.run,s.seq,s.station,s.code,s.arrival,s.departure from stop s
   join run r on r.id=s.run where r.record='dated_plan' and r.source in (?,?,?) order by s.run,s.seq""",(SOURCE,PRE,POST))
  for r,group in __import__('itertools').groupby(q,key=lambda a:a[0]):
   ident=idx.get(r)
   if not ident:continue
   calls=[v[1:] for v in group]
   if len(calls)<2 or any(v[3] is None or v[4] is None or v[4]<v[3] for v in calls) or any(z[3]<=a[4] for a,z in zip(calls,calls[1:])):continue
   fp=h(calls)
   mult[(*ident[:5],fp)].append((r,*ident[5:]))
  out=[];skips=collections.Counter()
  for group,ls in mult.items():
   pending=[x for x in ls if not x[3]]
   if not pending:continue
   all_bindings={x[3] for x in ls if x[3]}
   if len(all_bindings)!=1:
    skips['none' if not all_bindings else 'conflicting_donors']+=len(pending);continue
   co=next(iter(all_bindings)); v,label=labels[co]
   if v!='automatic_reference' or not eligible_label(label):
    skips['no_explicit_whole_run_donor']+=len(pending);continue
   src=min((x for x in ls if x[3]),key=lambda q:(q[1]!='2026-12-03',q[1],q[0]))
   if not b.execute('select 1 from motion where run=? and day=? and stationary=0 limit 1',(src[0],src[1])).fetchone():
    skips['no_direct_donor_motion']+=len(pending);continue
   for n in pending:
    assert n[1]!=src[1]
    count[n[1]]+=1
    out.append([n[1],n[0],src[1],src[0],co,group[-1],n[4],group[0]])
 report=dict(graph=graph_sig(),formal_baseline=focus,candidate_count=len(out),group_count=len(mult),
  candidates_by_day=sorted(count.items()),skips=dict(skips),rows=sorted(out),status='exact full stop clocks candidate; strict geometry/motion and native replay pending')
 (P/'dated-reuse-candidates.json').write_text(json.dumps(report,separators=(',',':'))+'\n',encoding='utf8')
 print(json.dumps({k:v for k,v in report.items() if k not in ('rows','formal_baseline')}),flush=True)
