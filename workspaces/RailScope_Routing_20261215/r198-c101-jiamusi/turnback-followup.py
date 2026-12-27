"""Revalidate archived explicit-turnback whole routes on each source operating day."""
import collections,itertools,json
from pathlib import Path
P=Path(__file__).resolve().parent; W=P.parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import ARCHIVES,scan,travel
from route_seam_events import seam_kind
def read(p): return json.loads(p.read_text('utf-8-sig'))
days=('2026-12-03','2026-12-18')
source=W/'r168-single-gate-100'
paths={
 'C110':source/'jiamusi-reverse-case-003-C110.json',
 'C948':source/'jiamusi-reverse-case-004-C948.json',
 'C260':source/'r169-tanghai-reverse-case-005-C260.json'}
archive_rows=read(W/'r171-national-reversal-inventory'/'R176-09-dated-reversal-verification.json')['rows']
out={'revision':graph_sig(),'formal_writes':0,'cases':[],'inventory':[]}
with opened(BASE) as b,opened(CAN) as g:
  c=Scoped(g,b,());gs,_=sources(g)
  for code,p in paths.items():
    initial=read(p)
    k=initial['id'].split(':')[-1]
    catalog=tuple({tuple(tuple(tuple(x) for x in leg) for leg in z['route']) for z in initial['options']})
    typical=stops(b,initial['id'])
    for day in days:
      rid='GTFS:'+day.replace('-','')+':'+k
      r=b.execute('select * from run where id=? and day=?',(rid,day)).fetchone()
      o=dict(run=rid,code=code,day=day,status='no_dated_run',valid=[],refused={},source_record=p.name)
      out['cases'].append(o)
      if not r: continue
      ss=stops(b,rid)
      feed=scan(*ARCHIVES[r[10]],{k})
      same=(''.join(day.split('-')),feed[0].get(k)) in feed[1]
      exact=same and sorted(feed[2].get(k,[]))==[(x[1]+1,x[2],x[4],x[5]) for x in ss]
      o.update(reference=r[11],stops=ss,dated_clock_match=exact,candidates=len(catalog),dwell=ss[1][5]-ss[1][4])
      if not exact or len(ss)!=3 or [x[2] for x in ss]!=[x[2] for x in typical]:
        o['status']='source_clock_or_station_sequence_changed';continue
      no=collections.Counter()
      for route in catalog:
        a,z=route
        if any(c.edge(v[0]) for v in a+z) or not c.search.validate([a]) or not c.search.validate([z]):
          no['not_valid_in_current_graph']+=1;continue
        seam=seam_kind(a,z,arrival=ss[1][4],departure=ss[1][5],connected=c.search.compatible)
        if seam!='reversal_candidate':
          no[seam]+=1;continue
        ts=[travel(c,L,code) for L in route]
        if not all(0<s<=T[4]-S[5] for s,(S,T) in zip(ts,itertools.pairwise(ss))):
          no['outside_timetable']+=1;continue
        clip=a[-1];geom=gs(clip[0])
        face=contact(g,gs,ss[1][2],clip[0],clip[3])['positive']
        o['valid'].append(dict(track=clip[0],fraction=clip[3],source_way=geom[0],arrive_forward=clip[1],depart_forward=z[0][1],seconds=ts,passenger_contact=face,route=route))
      o['refused']=dict(no)
      o['status']='dated_whole_turnback_candidate_only' if o['valid'] else 'no_whole_turnback_in_tested_candidates'
  # Read current bindings and event types in one batched lookup, do not count old reports as fresh repairs.
  ids={r['run'] for r in archive_rows}
  bound=set(); events=set()
  for batch in (list(sorted(ids))[i:i+450] for i in range(0,len(ids),450)):
    p=','.join('?'*len(batch))
    bound.update(x[0] for x in b.execute('select id from run where corridor is not null and id in ('+p+')',batch))
    events.update(tuple(x) for x in b.execute("select i.representative_run,e.seq from train_operating_instance i join train_identity_event e on e.instance_id=i.instance_id where e.kind='direction_change' and i.representative_run in ("+p+")",batch))
  for r in archive_rows:
    out['inventory'].append(dict(run=r['run'],day=r['day'],code=r['code'],station=r['station'],seq=r['seq'],whole_reference_now=r['run'] in bound,explicit_turnback_now=(r['run'],r['seq']) in events,source_previous_stage=r['status'],triple=r['triple']))
out['counts']={'inventory_rows':len(out['inventory']),'distinct_dated_runs':len({v['run'] for v in out['inventory']}),'whole_references':len({v['run'] for v in out['inventory'] if v['whole_reference_now']}),'turnback_events':sum(r['explicit_turnback_now'] for r in out['inventory']), 'targeted_valid':sum(bool(r['valid']) for r in out['cases'])}
out['inventory'].sort(key=lambda r:(r['station'],r['code'],r['day'],r['seq']))
for r in out['cases']:r['valid'].sort(key=lambda v:(not bool(v['passenger_contact']),v['track'],v['fraction'],sum(v['seconds'])))
(P/'turnback-followup.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
print(json.dumps(out['counts']))
for r in out['cases']:
 print(r['day'],r['code'],r['status'],len(r['valid']),sorted({o['source_way'] for o in r['valid']}),sum(bool(o['passenger_contact']) for o in r['valid']))
