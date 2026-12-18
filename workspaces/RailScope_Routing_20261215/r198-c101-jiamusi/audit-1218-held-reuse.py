"""Give remaining runs explicit blocked rows; keep all proven dates untouched."""
import collections,csv,itertools,json,runpy
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
b=g['opened'](g['BASE']); c=g['opened'](g['CAN'])
allow=set()
for eid,tags in c.execute('select e.id,o.tags from entity e join edge ed on ed.id=e.id join source_object o on o.ref=e.source_ref where e.class=? and e.status=?',('yard','operating')):
 v=json.loads(tags)
 if v.get('railway')=='rail' and v.get('gauge') in (None,'1435') and v.get('usage')!='freight' and v.get('railway:traffic_mode')!='freight' and v.get('passenger')!='no' and v.get('access') not in ('no','private') and v.get('electrified')!='no':allow.add(eid)
q=g['Scoped'](c,b,allow)
rows=json.loads((P/'dated-reuse-1218-yard-holds.json').read_text('utf8'))
counts=collections.Counter(); cohort=collections.Counter(); retime=collections.Counter()
from frontier_exact import travel
with (P/'dated-1218-manual-holds.csv').open('w',encoding='utf-8-sig',newline='') as f:
 emit=csv.writer(f)
 emit.writerow(['date','train','run','donor','issue','seq','from_station','to_station','incoming_way','outgoing_way','evidence'])
 for t,initial,meta in rows:
  r='GTFS:20261203:'+t.split(':',2)[-1];D=g['run'](b,t)
  if D[7]:continue
  sub=collections.Counter()
  if initial=='different_dated_station_calls':
   a,z=(g['calls'](b,k) for k in (r,t))
   if [k[1:3] for k in a]==[k[1:3] for k in z]:
    mm=b.execute("select distinct m.start,m.end,l.origin,l.destination,l.edges from motion m join leg l on l.id=m.leg where m.run=? and stationary=0 order by m.start",(r,)).fetchall()
    st='same_geometry_new_times_possible' if len(mm)==len(z)-1 else 'no_matching_source_motion'
    if st.startswith('same_geometry'):
     for (x,y),m in zip(itertools.pairwise(z),mm):
      paths=[tuple(p) for p in json.loads(m[4]) if abs(p[2]-p[3])>1e-8]
      if (x[1],y[1])!=m[2:4] or any(q.edge(e) for e,*_ in paths) or not q.search.validate([paths]):
       st='same_stops_route_needs_review';break
      if x[4] is None or y[3] is None or y[3]-x[4]<travel(q,paths,D[1]):
       st='new_running_time_too_short_or_missing';break
    retime[st]+=1
    for x,y in zip(a,z):
     if x[3:5]!=y[3:5]:emit.writerow([D[0],D[1],t,r,st,y[0],y[1],y[1],'','',g['js']({'old':x[3:5],'new':y[3:5]})])
   else:
    st='changed_station_order'
    emit.writerow([D[0],D[1],t,r,st,'','','','','',g['js']({'old':[x[1] for x in a],'new':[x[1] for x in z]})])
   counts[st]+=1
   continue
  elif initial=='current_graph_directed_chain_rejected':
   source=b.execute("""select distinct m.start,m.end,l.origin,l.destination,l.edges
      from motion m join leg l on l.id=m.leg where m.run=? and stationary=0 order by m.start""",(r,)).fetchall()
   chain=[(i,tuple(x)) for i,L in enumerate(source) for x in json.loads(L[4]) if abs(x[2]-x[3])>1e-8]
   for _,(e,_,_,_) in chain:q.edge(e)
   for (i,a),(j,z) in itertools.pairwise(chain):
    if q.search.compatible(a,z):continue
    n0=q.search.endpoint(a,False);n1=q.search.endpoint(z,True)
    if a[0]==z[0]: why='same_track_reverse_or_fraction_conflict'
    elif n0!=n1:why='nonmatching_graph_nodes'
    elif n0 in q.search.crossings:why='crossing_not_proven_switch_or_straight'
    else:why='station_port_or_turn_conflict'
    sub[why]+=1;key=(why,q.sources[a[0]],q.sources[z[0]])
    cohort[key]+=1
    emit.writerow([D[0],D[1],t,r,why,i,source[i][2],source[j][3],key[1],key[2],g['js']({'nodes':[n0,n1],'directions':[a[1],z[1]],'fractions':[a[3],z[2]]})])
   if not sub:emit.writerow([D[0],D[1],t,r,initial,'','','','','','nonlocal chain validation'])
  else:emit.writerow([D[0],D[1],t,r,initial,'','','','','',g['js'](meta)])
  counts[initial]+=1
out={'remaining_run_count':sum(counts.values()),'reasons':dict(counts),'changed_clock_subsets':dict(retime),'junction_priority':cohort.most_common(25)}
(P/'dated-1218-manual-holds-summary.json').write_text(g['js'](out)+'\n',encoding='utf8')
print(g['js'](out),flush=True)
