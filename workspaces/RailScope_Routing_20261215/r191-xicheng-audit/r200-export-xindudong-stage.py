"""Export Xindudong's exact switch witness and affected dated train-row keys."""
import hashlib,json,itertools,collections
from datetime import datetime
from pathlib import Path
P=Path(__file__).resolve().parent;W=P.parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
def read(n):return json.loads((P/n).read_text('utf-8-sig'))
old=read('R199-xindudong-connector-ab.json'); trace=read('R200-xindudong-fork-trace.json')
sources_now={z['id']:z for z in read('R200-osm-xindudong-ways.json')['elements']}
assert old['graph']==trace['graph']==graph_sig()
assert all(datetime.fromisoformat(z['timestamp'].replace('Z','+00:00'))<datetime.fromisoformat('2026-12-03T00:00:00+08:00') for z in sources_now.values())
PILOT=old['connector']; WID=1230072465
local={}; preferred=[]
with opened(BASE) as b,opened(CAN) as g:
 c=Scoped(g,b,())
 a,z,m,fw,rv=g.execute('select from_node,to_node,meters,forward,reverse from edge where id=?',(PILOT,)).fetchone()
 old_nodes=[g.execute('select source_ref from node where id=?',(t,)).fetchone()[0] for t in [a,z]]
 assert [int(n.split(':')[-1]) for n in old_nodes]==sources_now[WID]['nodes']
 assert g.execute('select status,class from entity where id=?',(PILOT,)).fetchone()==('operating','unknown')
 assert c.edge(PILOT)=='track_class_not_admitted:unknown'
 c.graph.edges[PILOT]=(a,z,m,'crossover',fw,rv);c.cap[PILOT]=None;c.search.crossing_sources[PILOT]=old['connector_source']
 for p in trace['trace']:
  if p['mode']!='pilot' or not (p['north_to_south'] or p['south_to_north']):continue
  case='north_to_south' if p['north_to_south'] else 'south_to_north'
  arr=next(t['edges'] for t in p['arrival']['examples'] if t and t['side']==case.split('_')[0])
  dep=next(t['edges'] for t in p['departure']['examples'] if t and t['side']==case.split('_')[-1])
  assert arr[-1][0]==dep[0][0]==p['edge']
  assert arr[-1][1]==dep[0][1]==p['direction']
  assert abs(arr[-1][3]-dep[0][2])<1e-8
  assert sum(v[0]==PILOT for v in arr+dep)==1
  for v in arr+dep:
   if v[0]!=PILOT:assert not c.edge(v[0])
  assert c.search.validate([arr,dep])
  local[case]=dict(platform=p['platform'],stop_edge=p['edge'],arrive_and_depart_direction=p['direction'],stop_fraction=p['fraction'],clips=[arr,dep],meters=round(sum(c.graph.edges[v[0]][2]*abs(v[3]-v[2]) for v in arr+dep),1))
 assert set(local)=={'north_to_south','south_to_north'}
 for r in old['owners']:
  seq=(r['prev'],'EWW',r['next'])
  if seq not in [('DYW','EWW','ICW'),('ICW','EWW','DYW')]: continue
  case='north_to_south' if seq[0]=='DYW' else 'south_to_north'
  s=stops(b,r['run']); at=r['seq']
  assert [x[2] for x in s[at-1:at+2]]==list(seq)
  assert r['arrival_seconds']==s[at][4]-s[at-1][5] and r['departure_seconds']==s[at+1][4]-s[at][5]
  preferred.append(dict(run=r['run'],date=r['day'],code=r['code'],station_stop_seq=at,timetable_stop_count=len(s),stations=seq,
      local_witness=case,booked_seconds=[r['arrival_seconds'],r['departure_seconds']],currently_bound=bool(r['corridor']),
      timetable_sha256=hashlib.sha256(json.dumps(s,ensure_ascii=False,separators=(',',':')).encode()).hexdigest(),
      status='local_diagnostic_only_connect_real_distant_port_before_staging_full_run'))
 days=collections.Counter((q['date'],q['currently_bound']) for q in preferred)
 assert len(preferred)==14 and sum(not r['currently_bound'] for r in preferred)==9
 report=dict(schema='railscope.local-class-differential/1',graph=old['graph'],scope='in memory only, do not inject into a formal graph',
             source=dict(way=WID,version=sources_now[WID]['version'],nodes=old_nodes,original_class='unknown',trial_role='platform approach connector',meters=m),
             paths=local,apply_candidates=preferred,source_links=[f'https://www.openstreetmap.org/way/{i}' for i in sorted(sources_now)],
             untouched_timetables=True,formal_writes=0)
(P/'R200-xindudong-local-staging.json').write_text(json.dumps(report,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
print('dated queue',dict(days),'local witnesses km',{k:round(v['meters']/1000,4) for k,v in local.items()})
