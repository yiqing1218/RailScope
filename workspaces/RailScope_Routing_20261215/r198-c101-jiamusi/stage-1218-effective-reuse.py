"""12/18 reuse: compare the source run's effective replay rather than the corridor's default parts."""
import collections,functools,itertools,json,math,runpy,sys,os
from pathlib import Path
from contextlib import closing
P=Path(__file__).resolve().parent
A=runpy.run_path(str(P/'apply-dated-reuse.py'))
M=runpy.run_path(str(P/'scan-dated-reuse.py'))
for k in ('opened','BASE','CAN','graph_sig','h','Scoped','one','calls','motions','check_target','run','counts','js'):globals()[k]=A[k]
straight_archive=os.environ.get('RS_REUSE_BATCH')=='1218-crossing-straight'
yard_archive=straight_archive or os.environ.get('RS_REUSE_BATCH')=='1218-yard-inherit'
S=P/('dated-reuse-1218-crossing-validated.json' if straight_archive else 'dated-reuse-1218-yard-validated.json' if yard_archive else 'dated-reuse-1218-effective-validated.json')
D='2026-12-18';SD='2026-12-03'
out=[]; refused=collections.Counter(); mode=collections.Counter(); details=[]
def finish(t,why,detail=None):
 refused[why]+=1;details.append([t,why,detail])
with closing(opened(BASE)) as b,closing(opened(CAN)) as map0:
 allowed=set()
 if yard_archive:
  for eid,tags in map0.execute('select e.id,o.tags from entity e join edge ed on ed.id=e.id join source_object o on o.ref=e.source_ref where e.class=? and e.status=?',('yard','operating')):
   v=json.loads(tags)
   if v.get('railway')=='rail' and v.get('gauge') in (None,'1435') and v.get('usage')!='freight' and v.get('railway:traffic_mode')!='freight' and v.get('passenger')!='no' and v.get('access') not in ('no','private') and v.get('electrified')!='no':allowed.add(eid)

 ctx=Scoped(map0,b,allowed)
 split_pass=set()
 if straight_archive:
  rawturn=ctx.search.turn
  angle_limit=math.cos(math.radians(6))
  delta=math.cos(math.radians(12))
  @functools.lru_cache(None)
  def arms(n):
   links={}
   from shapely import from_wkb
   raw=map0.execute("""select d.id,d.from_node,d.to_node,g.wgs84_wkb,e.kind,e.status
      from edge d join entity e on e.id=d.id join geometry g on g.entity_id=e.id
      where d.from_node=? or d.to_node=?""",(n,n))
   for eid,a,z,wb,k,st in raw:
    if k!='rail' or st not in ('operating','unknown'):continue
    sh=from_wkb(wb)
    if sh.geom_type!='LineString' or len(sh.coords)<2:continue
    if n not in (a,z) or a==z:continue
    seq=list(sh.coords if a==n else list(sh.coords)[::-1])
    x,y=seq[0]
    scale=math.cos(math.radians(y))
    pts=[((v[0]-x)*scale,v[1]-y) for v in seq[1:] if v[:2]!=(x,y)]
    if not pts:continue
    vx,vy=next((X,Y) for X,Y in pts if math.hypot(X,Y)>2e-6) if any(math.hypot(X,Y)>2e-6 for X,Y in pts) else pts[-1]
    ll=math.hypot(vx,vy)
    if ll>0:links[eid]=(vx/ll,vy/ll)
   return links
  def turn(n,inc,out):
   if rawturn(n,inc,out):return True
   if n not in ctx.search.crossings or inc[0]==out[0]:return False
   links=arms(n)
   if inc[0] not in links or out[0] not in links or not (2<=len(links)<=4):return False
   def continuation(e):
    u=links[e]
    return sorted([(-(u[0]*v[0]+u[1]*v[1]),j) for j,v in links.items() if j!=e],reverse=True)
   f,z=continuation(inc[0]),continuation(out[0])
   if f[0][1]!=out[0] or z[0][1]!=inc[0] or min(f[0][0],z[0][0])<angle_limit:return False
   if any(len(l)>1 and l[1][0]>=delta for l in (f,z)):return False
   if not ctx.graph.permits_turn(inc,out):return False
   split_pass.add((n,inc[0],out[0],round(math.degrees(math.acos(max(-1,min(1,f[0][0])))),3)))
   return True
  ctx.search.turn=turn
 @functools.lru_cache(None)
 def leg(key):
  a,z,raw,G=one(b,'select origin,destination,edges,points from leg where id=?',(key,))
  clips=tuple(tuple(x) for x in json.loads(raw) if abs(x[2]-x[3])>1e-8)
  shape=json.loads(G)
  if not clips or len(shape)<2 or not all(len(z)==3 and all(math.isfinite(v) for v in z) for z in shape):
   return None,'empty_or_nonfinite'
  if shape[-1][2]<=0 or any(b0[2]<a0[2] for a0,b0 in itertools.pairwise(shape)):
   return None,'invalid_points_distance'
  return (a,z,clips,shape[0][:2],shape[-1][:2]),None
 def older_policy(r,co):
  x=one(b,'select verification,source from corridor where id=?',(co,))
  e=one(b,'select strategy,evidence from reference_route_recovery where run=?',(r,))
  labels=' '.join([x[1],e[0] if e else '']).lower()
  if x[0]!='automatic_reference' or any(w in labels for w in ('\u6a21\u62df','simulat','counterfactual','isolated')):
   return False
  if e:
   proof=json.loads(e[1])
   if proof.get('model') in ('simulation','simulation_reference') or str(proof.get('scope','')).lower().startswith('simulation'):return False
  return True
 cold={}
 for t, in b.execute("select id from run where day=? and record='dated_plan' and corridor is null order by id",(D,)):
  if not t.startswith('GTFS:20261218:'):continue
  s='GTFS:20261203:'+t.split(':',2)[-1];src,tgt=run(b,s),run(b,t)
  if not src or not src[7]:continue
  raw=calls(b,s)
  if raw!=calls(b,t):
   finish(t,'different_dated_station_calls');continue
  fp=h(raw); co=src[7];reason=tgt[8]
  if not older_policy(s,co):
   finish(t,'simulation_or_scoped_reference');continue
  if not check_target(b,t,D,s,SD,co,reason,fp,'pre1228'):
   finish(t,'identity_provenance_or_target_guard');continue
  ms=motions(b,s,SD)
  chunks=collections.defaultdict(set)
  for bk,a,z,j,st in ms:chunks[a,z,j,st].add(bk)
  if not chunks or any(z<=a or st not in (0,1,2) or bk!=set(range(a//600,(z-1)//600+1)) for (a,z,j,st),bk in chunks.items()):
   finish(t,'invalid_or_missing_motion_window');continue
  travel=sorted((a,z,j) for a,z,j,st in chunks if st==0)
  if len(travel)!=len(raw)-1 or len(raw)<2:
   finish(t,'wrong_number_of_station_legs');continue
  chain=[]; bad=None; used=set()
  for (x,y),(a,z,j) in zip(itertools.pairwise(raw),travel):
   legs,e=leg(j)
   if e or (a,z)!=(x[4],y[3]) or legs[:2]!=(x[1],y[1]):
    bad=e or 'motion_stop_or_time';break
   chain.append(legs)
   used.add((a,z,j,0))
   if x[3] is not None and x[3]<x[4]:
    st=(x[3],x[4],j,1)
    if st not in chunks:bad='dwell_mismatch';break
    used.add(st)
  a0,z0,last=travel[-1]
  if raw[-1][3] is not None and raw[-1][4] is not None and raw[-1][3]<raw[-1][4]:
   used.add((raw[-1][3],raw[-1][4],last,2))
  if bad or set(chunks)!=used:
   finish(t,bad or 'extra_or_missing_motion_slice');continue
  if any(math.dist(a[4],z[3])>1e-7 for a,z in itertools.pairwise(chain)):
   finish(t,'legacy_replay_geometry_gap');continue
  paths=[a[2] for a in chain]
  issues=collections.Counter(filter(None,(ctx.edge(e) for p in paths for e,*_ in p)))
  if issues:
   key='current_graph_'+issues.most_common(1)[0][0]
   finish(t,key,dict(issues));continue
  split_pass.clear()
  if not ctx.search.validate(paths):
   finish(t,'current_graph_directed_chain_rejected');continue
  # Actual replay legs are authoritative if they match each scheduled leg. Do not compare
  # them with corridor.parts, which represents another train on a shared alignment.
  oldparts=json.loads(one(b,'select parts from corridor where id=?',(co,))[0])
  kind='effective_legs_differ_from_shared_defaults' if oldparts!=[j for a,z,j in travel] else 'verified_source_label_or_stationary_terminal'
  adopted_yard=sorted({e for p in paths for e,*_ in p if e in ctx.created})
  if straight_archive:
   if not split_pass:
    finish(t,'no_proven_straight_crossing_continuation');continue
   kind='current_alignment_straight_through_diamond_no_turn'
   details.append([t,'verified_straight_through_diamond',sorted(split_pass)])
  elif yard_archive:
   if not adopted_yard:
    finish(t,'not_an_existing_yard_reference');continue
   kind='exact_published_motion_with_operating_yard_rails'
  mode[kind]+=1
  sample=[travel[i][0]+(travel[i][1]-travel[i][0])//2 for i in sorted({0,len(travel)//2,len(travel)-1})]
  out.append([D,t,SD,s,co,fp,reason,'pre1228',h(ms),sample,len(raw)])
 report=dict(graph=graph_sig(),baseline=counts(b),valid=len(out),modes=dict(mode),excluded=dict(refused),rows=out)
 S.write_text(js(report)+'\n',encoding='utf8')
 (P/('dated-reuse-1218-crossing-holds.json' if straight_archive else 'dated-reuse-1218-yard-holds.json' if yard_archive else 'dated-reuse-1218-effective-holds.json')).write_text(js(details)+'\n',encoding='utf8')
 print(js({k:v for k,v in report.items() if k not in ('rows','baseline')}),flush=True)
