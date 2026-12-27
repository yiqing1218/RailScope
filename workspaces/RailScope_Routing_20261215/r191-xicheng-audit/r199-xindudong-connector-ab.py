"""R199 Xindudong: exact one-edge class A/B test, local geometry and dated applicability."""
import collections,functools,itertools,json,math,sys
from pathlib import Path
P=Path(__file__).resolve().parent; W=P.parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel,row
from throat import load_region,Port,Budget
from route_seam_events import seam_kind
def rd(p):return json.loads(p.read_text('utf8-sig'.replace('utf8','utf-8')))
E='d0178aa6-9be4-5ff6-bf11-f642bc73f809'; V='EWW'; DAY=('2026-12-03','2026-12-18')
S=rd(W/'r108-sichuan'/'r108-platforms.json')[V]
S=[tuple(a[:4]) for a in S]
TARGETS=[a[0] for a in S]
with opened(BASE) as b,opened(CAN) as g:
 gs,_=sources(g)
 normal=Scoped(g,b,())
 trial=Scoped(g,b,())
 assert normal.edge(E)=='track_class_not_admitted:unknown'
 (a,z,m,fw,rv,cl,st,ref,tag)=g.execute("""select d.from_node,d.to_node,d.meters,d.forward,d.reverse,e.class,e.status,e.source_ref,o.tags
 from edge d join entity e on e.id=d.id join source_object o on o.ref=e.source_ref where d.id=?""",(E,)).fetchone()
 assert (cl,st,ref)==('unknown','operating','osm:way:1230072465') and json.loads(tag)=={'gauge':'1435','railway':'rail'}
 _,_,_,x,y,_=row(b,'station',V)
 for c in (normal,trial):load_region(c,(x-.115,y-.09,x+.115,y+.09))
 assert E not in trial.graph.edges
 trial.graph.edges[E]=(a,z,m,'crossover',fw,rv);trial.cap[E]=None
 trial.sources[E]=ref;trial.search.crossing_sources[E]=ref
 if fw:trial.graph.adjacency[a].append((z,E,True))
 if rv:trial.graph.adjacency[z].append((a,E,False))
 @functools.lru_cache(None)
 def geom_clip(e,f):
  p=gs(e)[1].interpolate(f,normalized=True);return (p.x,p.y)
 def score_distance(e,f):
  q=geom_clip(e,f);return 111195*math.hypot((q[0]-x)*math.cos(math.radians(y)),q[1]-y)
 def oldclips(s):
  return [tuple(k) for k in json.loads(s) if abs(k[2]-k[3])>1e-8]
 affected=b.execute("select id,origin,destination,edges from leg where instr(edges,?)>0 order by id",(E,)).fetchall()
 assert len(affected)==7
 checks={}
 for lid,o,d,s in affected:
  L=oldclips(s);side=d==V; end=L[-1] if side else L[0]
  assert end[0]==E
  all_bad={k[0]:normal.edge(k[0]) for k in L if normal.edge(k[0])}
  for k in L:
   if k[0]!=E:trial.edge(k[0])
  f=end[3 if side else 2];p=geom_clip(E,f)
  actual=contact(g,gs,V,E,f)['positive']
  nearest=min(math.hypot((p[0]-q[0])*111195*math.cos(math.radians(y)),(p[1]-q[1])*111195) for e,_,f0,_ in S for q in [geom_clip(e,f0)])
  checks[str(lid)]=dict(origin=o,destination=d,role='arrival' if side else 'departure',non_admitted=all_bad,
      original_valid=bool(normal.search.validate([L])),connector_only_valid=bool(trial.search.validate([L])),
      original_has_passenger_contact=bool(actual),distance_to_nearest_mapped_platform_stop_m=round(nearest,1),station_end=end)
 print('old references',[(k,r['connector_only_valid'],r['distance_to_nearest_mapped_platform_stop_m']) for k,r in checks.items()],flush=True)
 @functools.lru_cache(None)
 def cached(model,ap,en,apdir,apf,to,f,dr):
  c=normal if model=='strict' else trial
  base=Port(en,apdir,apf,'legacy upstream or downstream anchor'); target=Port(to,dr,f,'platform evidence')
  A,Z=(base,target) if ap else (target,base)
  ax,zx=(geom_clip(en,apf),geom_clip(to,f)) if ap else (geom_clip(to,f),geom_clip(en,apf))
  res,_=c.search.pair([A],[Z],ax,zx,'fast',Budget(12500,24,20,4,.052),max_seconds=850,repeated=False)
  return [tuple(map(tuple,p['edges'])) for p in res['paths']],bool(res.get('candidate_limit')) or any(v.get('exhausted') for k in ('forward','reverse') for v in res.get(k,[]))
 def anchored(ap,old,e,f,dr,model):
  c=normal if model=='strict' else trial
  seen=set();q=[];hit=False
  indexes=range(len(old)-1,-1,-1) if ap else range(len(old))
  for j in indexes:
   a,b0,f0,z0=old[j];mid=(f0+z0)/2
   dm=score_distance(a,mid)
   band=next((i for i in (1200,2900,6200) if 550<dm<=i),None)
   if band is None or band in seen or a==E or c.edge(a):continue
   seen.add(band)
   clips,trunc=cached(model,ap,a,b0,mid,e,f,dr);hit|=trunc
   trimmed=old[:j]+[(a,b0,f0,mid)] if ap else [(a,b0,mid,z0)]+old[j+1:]
   if any(k[0]!=E and c.edge(k[0]) for k in trimmed) or (model=='strict' and any(k[0]==E for k in trimmed)):continue
   for tail in clips:
    result=c.search.validate([trimmed,tail] if ap else [tail,trimmed])
    if result:
     q.append(dict(clips=result,legacy_anchor=[a,b0,mid],uses_connector=any(v[0]==E for v in result),lower_bound_seconds=round(travel(c,result,'G'),3)))
  return q,hit
 trial_results=collections.defaultdict(list)
 search_limits=0
 for lid,o,d,s in affected:
  ap=d==V;old=oldclips(s)
  for e,sref,f,face in S:
   for dr in (True,False):
    if trial.edge(e) or not trial.graph.edges[e][4 if dr else 5]:continue
    for model in ('strict','pilot'):
     links,limited=anchored(ap,old,e,f,dr,model);search_limits+=limited
     if not links:continue
     pmin=min(links,key=lambda v:(v['lower_bound_seconds'],v['uses_connector']))
     trial_results[lid].append(dict(mode=model,stop_edge=e,stop_direction=dr,stop_fraction=f,platform=face,
       **pmin))
  print('checked leg',lid,len(trial_results[lid]),flush=True)
 rows=b.execute("""select r.day,r.id,r.code,r.corridor,s.seq,p.station,n.station,s.arrival-p.departure,n.arrival-s.departure
  from stop s join run r on r.id=s.run join stop p on p.run=s.run and p.seq=s.seq-1
  join stop n on n.run=s.run and n.seq=s.seq+1
  where s.station=? and r.record='dated_plan' and r.day in (?,?) order by r.day,r.id""",(V,*DAY)).fetchall()
 owners=[]
 for day,run,code,cor,seq,p,n,arr,dep in rows:
  v=dict(day=day,run=run,code=code,corridor=cor,seq=seq,prev=p,next=n,arrival_seconds=arr,departure_seconds=dep,local=[])
  owners.append(v)
  IN=[L for i,a0,z0,_ in affected if (a0,z0)==(p,V) for L in trial_results[i]]
  OUT=[L for i,a0,z0,_ in affected if (a0,z0)==(V,n) for L in trial_results[i]]
  if arr is None or dep is None:continue
  for a0,z0 in itertools.product(IN,OUT):
   if a0['mode']!=z0['mode'] or a0['stop_edge']!=z0['stop_edge'] or abs(a0['stop_fraction']-z0['stop_fraction'])>1e-7:continue
   if a0['lower_bound_seconds']>arr or z0['lower_bound_seconds']>dep:continue
   c=normal if a0['mode']=='strict' else trial
   s0=seam_kind(a0['clips'],z0['clips'],arrival=0,departure=1,connected=c.search.compatible)
   # A planned stop cannot be rescued by reversing without independent evidence.
   if not c.search.validate([a0['clips'],z0['clips']]):continue
   hit=dict(model=a0['mode'],stop_edge=a0['stop_edge'],direction=a0['stop_direction'],platform=a0['platform'],
            connector_used=a0['uses_connector'] or z0['uses_connector'],stage=s0,
            seconds=[a0['lower_bound_seconds'],z0['lower_bound_seconds']])
   if hit not in v['local']:v['local'].append(hit)
 counters=collections.Counter((v['day'],'has_strict_station_pair' if any(k['model']=='strict' for k in v['local']) else 'has_pilot_station_pair' if v['local'] else 'no_station_pair_in_reused_prefixes') for v in owners)
 formal=b.execute("select day,count(*),count(corridor) from run where day in (?,?) and record='dated_plan' group by day",DAY).fetchall()
 assert len(checks)==7 and all(not x['original_has_passenger_contact'] for x in checks.values())
 assert len({v['run'] for v in owners})==len(owners)
 o=dict(graph=graph_sig(),connector=E,connector_source=ref,read_only=True,old_leg_checks=checks,local_candidates=dict(trial_results),search_budget_indicators=search_limits,
        owner_counts=[(d,s,n) for (d,s),n in counters.items()],owners=owners,formal=formal,cache=cached.cache_info()._asdict(),
        limitations=['one-edge class pilot only','local platform paths do not prove full run or exact dispatched track','search does not certify nonexistence'])
(P/'R199-xindudong-connector-ab.json').write_text(json.dumps(o,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
print(json.dumps({k:o[k] for k in ('owner_counts','formal','cache','search_budget_indicators')}),flush=True)
