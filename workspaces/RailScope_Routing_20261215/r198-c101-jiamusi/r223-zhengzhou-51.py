"""Read-only Zhengzhou diamond cohort: exact signed anchor reuse, not route publication."""
import collections, functools, itertools,json,runpy,sys
from pathlib import Path
from contextlib import closing
P=Path(__file__).resolve().parent if __file__!='<stdin>' else Path.cwd()
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
for key in ('opened','BASE','CAN','graph_sig','Scoped','one','js','run','calls','h'):globals()[key]=g[key]
from frontier_exact import sources,contact,travel,stops
def J(f):return json.loads((P/f).read_text('utf8'))
gj=graph_sig()
DX='2026-12-03'
crosses={'osm:node:8181494860','osm:node:8181494870'}
r=J('R204-cross-date-repair-index.json')
assert r['summary']['graph']==gj
R=next(q for q in r['rank'] if set(q['nodes'])==crosses)
archive={x['run'].rsplit(':',1)[1]:x for f in ('formal-1203-crossing-quarantine.json','formal-1203-crossing-quarantine-dependent.json') for x in J(f)['runs'] if x['run'].startswith('GTFS:20261203:')}
d=J('R202-diamond-bypass-secondary.json')
assert d['graph']==gj
witness={}
for r0 in d['results']:
 if r0['junction'] in crosses:
  for x in r0['candidates']:
   if x['original_trace_with_local_change_fully_valid']:
    p=tuple(tuple(q) for q in x['bypass'])
    witness.setdefault(p,[]).append(r0['example'])
assert len(R['source_trip_keys'])==51 and len(witness)>=2
# Four services enter the same throat from a different station track. Trim the independently
# found positive and negative directed witnesses only at exact common rail positions.
inner_ids={'2f7c71f5-3a19-521c-a53f-af39ac110d99','a94d0f58-1732-5527-8ac2-26df0a6bbea1'}
trimmed={}
for p,examples in witness.items():
 hit=[i for i,e in enumerate(p) if e[0] in inner_ids]
 if len(hit)!=2:continue
 a,z=hit; p2=((*p[a][:2],.5,p[a][3]),)+p[a+1:z]+((*p[z][:3],.5),)
 trimmed[p2]=examples
assert len(trimmed)>=2
def contains(t,f):return min(t[2:])-1e-8<=f<=max(t[2:])+1e-8
def clip(t,x,y):return (*t[:2],x,y)
def splice(orig,p):
 a,z=p[0],p[-1]
 for i,x in enumerate(orig):
  if x[:2]!=a[:2] or not contains(x,a[2]):continue
  for j,y in enumerate(orig[i+1:],i+1):
   if y[:2]!=z[:2] or not contains(y,z[3]):continue
   # Only replace a window containing both recorded forbidden transitions.
   new=orig[:i]+(clip(x,x[2],a[2]),)+p+(clip(y,z[3],y[3]),)+orig[j+1:]
   yield i,j,tuple(q for q in new if abs(q[2]-q[3])>1e-8)
with closing(opened(BASE)) as b,closing(opened(CAN)) as c:
 gs,_=sources(c)
 @functools.lru_cache(None)
 def platform(s,e,f):
  v=contact(c,gs,s,e,f)
  return bool(v['positive'])
 def archived(t):
  return b.execute("""select m.start,m.end,leg.id,leg.origin,leg.destination,leg.edges
   from (select distinct start,end,leg from quarantine_crossing_motion_v1 where run=? and stationary=0) m
   join leg on leg.id=m.leg order by m.start,m.end,m.leg""",(t,)).fetchall()
 out=[]
 q=Scoped(c,b,())
 for k in R['source_trip_keys']:
  t=archive[k];ri=t['run']; rr=run(b,ri); ss=calls(b,ri)
  legs=archived(ri)
  assert len(legs)==len(ss)-1
  L=[tuple(tuple(x) for x in json.loads(v[-1]) if abs(x[2]-x[3])>1e-8) for v in legs]
  source_geom={e for v in L for e,*_ in v}
  F=Scoped(c,b,source_geom)
  for e in source_geom:F.edge(e)
  per=[]; original_bad=[]; local_count=0
  for i,(p,l,s0,z0) in enumerate(zip(L,legs,ss,ss[1:])):
   assert l[:2]==(s0[4],z0[3]) and l[3:5]==(s0[1],z0[1])
   have={(a[0],a[1],z[0],z[1]) for a,z in itertools.pairwise(p)}
   positions=collections.defaultdict(set)
   for j,(a,z) in enumerate(itertools.pairwise(p)):
    for n,e,dr,e2,dr2,arg in t['proof']:
     if (a[0],a[1],z[0],z[1])==(e,dr,e2,dr2):positions[n].add(j)
   old=None if any(F.edge(e) for e,*_ in p) else F.search.validate([p])
   if not old:original_bad.append(i)
   C={}
   if old:C[tuple(old)]=dict(kind='existing_strict')
   fixes=[]
   if set(positions)==crosses:
    pr=set.union(*positions.values())
    for group in (witness,trimmed):
     for path,examples in group.items():
      for u,v,joined in splice(p,path):
       if not all(u<=k<v for k in pr):continue
       if any(F.edge(e) for e,*_ in joined):continue
       valid=F.search.validate([joined])
       if not valid:continue
       floor=travel(F,valid,rr[1])
       if not (0<floor<=l[1]-l[0]):continue
       C.setdefault(tuple(valid),dict(kind='exact_two_crossing_bypass',anchor_scope='trimmed exact matching rail' if group is trimmed else 'full original witness',examples=examples,window=[u,v],bound_s=floor,geometry_hash=h(valid),anchor_clips=[path[0][:3],(*path[-1][:2],path[-1][3])],patch=path))
     if C:break
    fixes=list(C.values())
    local_count+=int(bool(fixes))
   per.append((C,sorted(positions)))
  whole=None; route_gates=[]; broken=[i for i,(x,n) in enumerate(per) if not x]
  if not broken:
   for v in itertools.islice(itertools.product(*[list(x) for x,n in per]),1024):
    if F.search.validate(v):
     whole=v;break
  if whole:
   loc=[(x[0][0],x[0][2]) for x in whole]+[(whole[-1][-1][0],whole[-1][-1][3])]
   for s,(e,f) in zip(ss,loc):
    ok=platform(s[1],e,f)
    route_gates.append(dict(seq=s[0],station=s[1],edge=e,fraction=f,contact=ok))
  local_stops=[]
  for i,(choices,sites) in enumerate(per):
   if not choices or set(sites)!=crosses:continue
   path=next(iter(choices))
   for j,e,f in [(i,path[0][0],path[0][2]),(i+1,path[-1][0],path[-1][3])]:
    local_stops.append(dict(seq=ss[j][0],station=ss[j][1],edge=e,fraction=f,contact=platform(ss[j][1],e,f)))
  record=dict(run=ri,code=rr[1],formally_bound=bool(rr[7]),old_bad_legs=original_bad,local_count=local_count,still_broken_legs=broken,whole_topology=bool(whole),whole_gates=route_gates,whole_section_fps=[h(p) for p in whole] if whole else [],local_endpoint_gates=local_stops,
   affected=[dict(seq=i,from_station=ss[i][1],to_station=ss[i+1][1],nodes=n,choices=list(x.values())) for i,(x,n) in enumerate(per) if n])
  out.append(record)
  print(rr[1],local_count,broken,bool(whole),sum(v['contact'] for v in route_gates),len(route_gates),flush=True)
 counts=b.execute("select day,count(*),count(corridor) from run where record='dated_plan' and day in ('2026-12-03','2026-12-16','2026-12-18') group by day").fetchall()
 summary=dict(group=len(out),coverage_dict=dict(collections.Counter(f"{x['local_count']}:{x['whole_topology']}" for x in out)),formal_readback=counts,
  wholegates_clear=sum(bool(x['whole_gates']) and all(r['contact'] for r in x['whole_gates']) for x in out),formal_new=0)
 print(js(summary),flush=True)
 report=dict(graph=gj,summary=summary,rows=out,scope='planning topology and platform geometry only; no traffic authority or formal new bindings')
 if '--save' in sys.argv:(P/'R223-zhengzhou-51.json').write_text(js(report)+'\n',encoding='utf8')
