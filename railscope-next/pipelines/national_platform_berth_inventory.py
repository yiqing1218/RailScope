"""Stage 02: inventory exact known rail contacts for every unresolved scheduled call."""
import argparse,csv,functools,hashlib,json,sqlite3
from collections import Counter,defaultdict
from datetime import date
from pathlib import Path
from itertools import pairwise
def main():
 a=argparse.ArgumentParser(description=__doc__)
 a.add_argument('--root',type=Path,required=True);a.add_argument('--out',type=Path,required=True)
 a.add_argument('--day',default='2026-12-03')
 p=a.parse_args();day=date.fromisoformat(p.day).isoformat()
 base=p.root.resolve()/'data/processed/railscope-next'
 canon=base/'packs/china-osm-202609-v3/canonical.sqlite'; rs=base/'research/research.sqlite'
 rd=lambda q:sqlite3.connect(q.as_uri()+'?mode=ro',uri=True)
 g=rd(canon); b=rd(rs);b.execute('begin');g.execute('begin')
 total,bound=b.execute("select count(*),count(corridor) from run where day=? and record='dated_plan'",(day,)).fetchone()
 calls=defaultdict(list)
 for id,code,i,s,rail in b.execute("""select r.id,r.code,s.seq,s.station,t.rail_id
     from run r cross join stop s on s.run=r.id cross join station t on t.id=s.station
     where r.day=? and r.record='dated_plan' and r.corridor is null order by r.id,s.seq""",(day,)):
  calls[id].append((code,i,s,rail))
 assert len(calls)==total-bound
 keys={(a[2],z[2]) for stops in calls.values() for a,z in pairwise(stops)}
 @functools.lru_cache(None)
 def e(k):
  return g.execute("""select en.source_ref,en.status,en.class,ed.forward,ed.reverse from edge ed join entity en on en.id=ed.id where ed.id=?""",(k,)).fetchone()
 def contact(z,arrival):
  k,forward,a,b=z[:4];q=e(k)
  if not q or q[1]!='operating' or q[2] in ('unknown','spur','freight') or not q[3 if forward else 4]:return None
  f=b if arrival else a
  if not (0<=f<=1):return None
  return (k,int(forward),round(float(f),9),q[0])
 ports=defaultdict(lambda:(set(),set()))
 skipped=Counter()
 for a,z,raw in b.execute("select origin,destination,edges from leg"):
  if (a,z) not in keys:continue
  try:
   E=json.loads(raw)
   f=contact(E[0],False);t=contact(E[-1],True)
  except (ValueError,IndexError,TypeError):
   skipped['malformed_interval']+=1; continue
  if f:ports[a,z][0].add(f)
  if t:ports[a,z][1].add(t)
  if not f or not t:skipped['one_or_more_unsupported_ports']+=1
 o=p.out.resolve();o.mkdir(exist_ok=True,parents=True);st=Counter();runcc=defaultdict(set);records=[]
 for rid,stops in calls.items():
  for j,(code,i,s,entity) in enumerate(stops):
   prev=stops[j-1][2] if j else None
   nex=stops[j+1][2] if j+1<len(stops) else None
   arrive=ports[prev,s][1] if prev else set()
   leave=ports[s,nex][0] if nex else set()
   if not entity: status='station_identity_unresolved'
   elif len(stops)==1:status='no_adjacent_calls'
   elif (prev and not arrive) or (nex and not leave):status='no_catalog_contact_for_at_least_one_side'
   else:status='port_candidates_require_platform_evidence'
   st[status]+=1;runcc[status].add(rid)
   records.append(dict(run=rid,code=code,seq=i,station=s,entity=entity,prev=prev,next=nex,arrival_count=len(arrive),departure_count=len(leave),status=status))
 summary=dict(phase=2,started=True,full_stage_resolved=False,dataset_day=day,denominator=total,formally_bound=bound,
  covered_runs=len(calls),covered_stop_calls=len(records),adjacent_directed_pairs=len(keys),calls_by_availability=dict(st),
  runs_by_availability={k:len(v) for k,v in runcc.items()},discarded_interval_candidates=dict(skipped),
  manifest_sha256=hashlib.sha256((canon.parent/'manifest.json').read_bytes()).hexdigest(),
  limits='Exact archived endpoint inventory, not a finding that a train stopped on a given track. Platform geometry and stop berth verification still required; no result modifies route or data.')
 with (o/'platform-berth-coverage.csv').open('w',encoding='utf-8-sig',newline='') as f:
  t=csv.DictWriter(f,fieldnames=list(records[0]));t.writeheader();t.writerows(records)
 saved=[dict(a=a,z=z,departures=sorted(ports[a,z][0]),arrivals=sorted(ports[a,z][1])) for a,z in sorted(keys)]
 (o/'platform-berth-ports.json').write_text(json.dumps(saved,ensure_ascii=False,separators=(',',':')),encoding='utf8')
 (o/'platform-berth-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
