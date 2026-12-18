"""Search independently for legal local bypasses at common real diamonds.
No reassignment or timetable writes; retain exact fixed directed outer clips."""
import collections,csv,functools,itertools,json,math,runpy,sys
from contextlib import closing
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
for key in ('opened','BASE','CAN','graph_sig','Scoped','one','js','run','calls'):globals()[key]=g[key]
from frontier_exact import sources,travel
from throat import load_region,Port,Budget
D='2026-12-18';SD='2026-12-03'
front=json.loads((P/'dated-1218-manual-holds-summary.json').read_text('utf8'))['junction_priority']
obs=list(csv.DictReader((P/'dated-1218-manual-holds.csv').open(encoding='utf-8-sig',newline='')))
target=[(k,n) for k,n in front if k[0]=='crossing_not_proven_switch_or_straight'][slice(8,18) if '--secondary' in sys.argv else slice(0,8)]
results=[]
with closing(opened(BASE)) as b,closing(opened(CAN)) as c:
 gs,_=sources(c)
 data=b.execute("select day,count(*),count(corridor) from run where record='dated_plan' and day in (?,?) group by day",(SD,D)).fetchall()
 for keys,n in target:
  aa,zz=keys[1:]
  picked={}
  for v in obs:
   if [v['issue'],v['incoming_way'],v['outgoing_way']]!=keys:continue
   k=(v['from_station'],v['to_station'])
   picked.setdefault(k,v)
  for (a,z),row in list(picked.items())[:2]:
   r=row['donor']; t=row['run']; X=run(b,t); stops0=calls(b,t)
   proof=json.loads(row['evidence']);ni=proof['nodes'][0]
   turn=c.execute('select longitude,latitude,source_ref from node where id=?',(ni,)).fetchone();lon,lat,osm=turn
   q=Scoped(c,b,())
   L=b.execute("select distinct m.start,m.end,m.leg,l.edges from motion m join leg l on l.id=m.leg where m.run=? and m.day=? and m.stationary=0 order by m.start",(r,SD)).fetchall()
   part=int(row['seq']); original=tuple(tuple(x) for x in json.loads(L[part][3]) if abs(x[2]-x[3])>1e-8)
   for e,*_ in original:q.edge(e)
   sites=[j for j,(x,y) in enumerate(itertools.pairwise(original)) if (q.sources.get(x[0]),q.sources.get(y[0]))==(aa,zz) and (x[1],y[1])==tuple(proof['directions'])]
   if not sites:continue
   j=sites[0]
   @functools.lru_cache(None)
   def px(e,f):
    p=gs(e)[1].interpolate(f,normalized=True);return p.x,p.y
   def coord(k):
    return px(k[0],(k[2]+k[3])/2)
   def dist(p,z=(lon,lat)):
    return 111195*math.hypot((p[0]-z[0])*math.cos(math.radians(lat)),p[1]-z[1])
   def picks(indexes):
    bands={}
    for idx in indexes:
     k=original[idx]
     if k[0] not in q.graph.edges:continue
     d=dist(coord(k))
     s=next((v0 for v0 in (450,1150,2400) if 75<=d<v0),None)
     if s is not None and s not in bands:bands[s]=idx
    return sorted(bands.items())
   an=picks(range(j,-1,-1));bn=picks(range(j+1,len(original)))
   load_region(q,(lon-.055,lat-.052,lon+.055,lat+.052))
   hit=[];tests=0;budget_hit=0
   for B in (450,1150,2400):
    A=next((i for band,i in reversed(an) if band<=B),None)
    Z=next((i for band,i in reversed(bn) if band<=B),None)
    if A is None or Z is None or A>=Z:continue
    e,di,f,h0=original[A]; e2,d2,f2,h2=original[Z]
    mid=(f+h0)/2;mid2=(f2+h2)/2
    if any(k.get('anchors')==[A,Z] for k in hit):continue
    p1,p2=Port(e,di,mid,'unchanged incoming original rail'),Port(e2,d2,mid2,'unchanged outgoing original rail')
    raw,_=q.search.pair([p1],[p2],px(e,mid),px(e2,mid2),'mixed',Budget(10000,6,12,3,.016),max_seconds=650,repeated=False)
    tests+=1
    budget_hit+=int(bool(raw.get('candidate_limit')) or any(x.get('exhausted') for d0 in ('forward','reverse') for x in raw.get(d0,[])))
    prefix=original[:A]+((e,di,f,mid),)
    suffix=((e2,d2,mid2,h2),)+original[Z+1:]
    original_local_len=sum((q.graph.edges[k[0]][2] if k[0] in q.graph.edges else 99999)*abs(k[3]-k[2]) for k in original[A:Z+1])
    for v in raw['paths']:
     L1=tuple(map(tuple,v['edges']))
     if not L1 or L1[0][:3]!=(e,di,mid) or L1[-1][3]!=mid2:continue
     newlen=sum(q.graph.edges[k[0]][2]*abs(k[3]-k[2]) for k in L1)
     if newlen>1.3*original_local_len+310:continue
     join=q.search.validate([prefix,L1,suffix])
     travel_secs=travel(q,join,X[1]) if join else None
     if travel_secs is not None and travel_secs>(L[part][1]-L[part][0]):continue
     hit.append(dict(anchors=[A,Z],fixed_ports=[[e,di,mid],[e2,d2,mid2]],bypass=L1,
        original_trace_with_local_change_fully_valid=bool(join),whole_leg=join,lower_bound_seconds=travel_secs,
        original_window_max_m=round(original_local_len,1),replacement_m=round(newlen,1)))
   result=dict(run=t,example=X[1],station_pair=[a,z],day=D,junction=osm,source_ways=[aa,zz],original_leg_index=part,shared_group_rows=n,
     search_attempts=tests,budget_indicators=budget_hit,candidates=hit[:12])
   results.append(result)
   print(js({k:v for k,v in result.items() if k!='candidates'}),len(hit),flush=True)
result=dict(graph=graph_sig(),formal_no_changes=True,corridor_batch=data,scope='bounded bypass candidates, not evidence of the actual assigned route or publishable whole-run proof',results=results)
(P/('R202-diamond-bypass-secondary.json' if '--secondary' in sys.argv else 'R202-diamond-bypass-probe.json')).write_text(js(result)+'\n',encoding='utf8')
