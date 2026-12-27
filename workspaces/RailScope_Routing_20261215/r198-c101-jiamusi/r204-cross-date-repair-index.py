"""Keep every operating date; identify work units and *candidate* dated consumers."""
import collections,itertools,json,runpy
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
b=g['opened'](g['BASE'])
R={}
nodes=collections.defaultdict(set)
for fn in ('formal-1203-crossing-quarantine.json','formal-1203-crossing-quarantine-dependent.json'):
 data=json.loads((P/fn).read_text('utf8'))
 assert data['graph']==g['graph_sig']()
 for w in data['runs']:
  r=w['run']
  if not r.startswith('GTFS:20261203:'):continue
  R[r.rsplit(':',1)[1]]=w
  for n,*_ in w['proof']:nodes[n].add(r.rsplit(':',1)[1])
def stops(s):
 return tuple((r[1],r[2]) for r in s)
def compact(parts):
 out=[]
 for row in parts:
  for e,d,a,z in json.loads(row[0]):
   if abs(a-z)<1e-8:continue
   a,z=round(a,8),round(z,8)
   if out and out[-1][:2]==(e,d) and out[-1][3]==a:
    out[-1]=(*out[-1][:3],z)
   else:out.append((e,d,a,z))
 return out
geometry={}
seen={}
for key,w in R.items():
 r=w['run'];source=g['calls'](b,r)
 p=b.execute("""select l.edges from (select distinct start,end,leg from quarantine_crossing_motion_v1
   where run=? and stationary=0 order by start,end,leg) m join leg l on m.leg=l.id""",(r,)).fetchall()
 assert len(p)==len(source)-1
 shape=g['h'](compact(p))
 geometry[key]=dict(r=r,reported=w['code'],footprint=shape,schedule_stops=stops(source),clocks=source,date_index=[])
 seen[key]=collections.Counter()
for t,d,co,why,source in b.execute("select id,day,corridor,reason,source from run where record='dated_plan' and id like 'GTFS:%' order by day"):
 x=t.rsplit(':',1)[-1]
 if x not in R:continue
 k=geometry[x]
 if d>='2026-12-28':state='other_timetable_period'
 else:
  a=g['calls'](b,t)
  if stops(a)!=k['schedule_stops']:state='different_station_sequence_or_train_alias'
  elif a!=k['clocks']:state='same_stations_different_clock'
  else:state='same_stations_and_clock'
 k['date_index'].append([d,t,state,bool(co)])
 seen[x][state]+=1
joined=collections.defaultdict(set)
for n,f in nodes.items():joined[frozenset(f)].add(n)
rank=[]
for group,NN in sorted(joined.items(),key=lambda v:(-len(v[0]),sorted(v[1]))):
 dates=collections.Counter()
 for x in group:dates.update(seen[x])
 rank.append(dict(nodes=sorted(NN),proven_wrong_1203_records=len(group),unique_archived_path_shapes=len({geometry[x]['footprint'] for x in group}),calendar_matches_needing_verification=dict(dates),source_trip_keys=sorted(group)))
total=collections.Counter()
for n in seen.values():total.update(n)
summary=dict(graph=g['graph_sig'](),unique_archived_failures=len({v['footprint'] for v in geometry.values()}),sample_trains=len(geometry),counted_dates=dict(total),group_count=len(rank))
with (P/'R204-cross-date-repair-index.json').open('x',encoding='utf8') as f:f.write(g['js'](dict(summary=summary,rank=rank,records=geometry))+'\n')
for q in rank[:6]:print({k:v for k,v in q.items() if k!='source_trip_keys'},flush=True)
print(summary,flush=True)
