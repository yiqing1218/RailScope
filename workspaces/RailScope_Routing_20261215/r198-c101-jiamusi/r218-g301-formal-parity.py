"""Read-only G301 formal editor parity gates (no admissions or publication)."""
import functools,itertools,json,math,runpy,sys
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py'))
from frontier_exact import sources
c=g['opened'](g['CAN']); base=g['opened'](g['BASE'])
fixture=P/'r218-g301-preview-verified'; t=g['opened'](fixture/'research.sqlite')
gs,_=sources(c)
s=g['calls'](base,'GTFS:20261203:240000G30140')
legs=json.loads(t.execute('select parts from corridor').fetchone()[0])
@functools.cache
def edge(e):
    row=c.execute("""SELECT e.source_ref,e.class,e.status,s.source_version,s.tags,a.from_node,a.to_node,a.meters,a.forward,a.reverse
     FROM entity e JOIN edge a USING(id) JOIN source_object s ON s.ref=e.source_ref WHERE e.id=?""",[e]).fetchone()
    return dict(zip(('source','class','status','version','tags','from','to','meters','forward','reverse'),row))
@functools.cache
def node(n):
    r=c.execute("select a.source_ref,s.tags from node a join source_object s on s.ref=a.source_ref where a.id=?",[n]).fetchone()
    k=c.execute("""select count(*) from edge a cross join entity e on e.id=a.id
     where (a.from_node=?1 or a.to_node=?1) and e.kind='rail' and e.status='operating'""",[n]).fetchone()[0]
    return r[0],json.loads(r[1]),k
def bearing(e,at):
    m=edge(e); geom=gs(e)[1]; f=min(10/m['meters'],.5); start=m['from']==at
    p=geom.interpolate(0 if start else 1,normalized=True); q=geom.interpolate(f if start else 1-f,normalized=True)
    return (math.degrees(math.atan2((q.x-p.x)*math.cos(math.radians(p.y)),q.y-p.y))%360)
full=[]; timing=[]
for i,(k,(a,b)) in enumerate(zip(legs,itertools.pairwise(s),strict=True)):
    p=json.loads(t.execute('select edges from leg where id=?',[k]).fetchone()[0]); full.extend((i,*x) for x in p)
    seconds=0.
    for eid,forward,lo,hi in p:
        info=edge(eid); raw=json.loads(info['tags']); cl=info['class']; valid=info['forward' if forward else 'reverse']
        assert info['status']=='operating' and valid and (hi>lo)==forward
        val=raw.get('maxspeed:forward' if forward else 'maxspeed:backward',raw.get('maxspeed'))
        known=int(val) if str(val).isdigit() and int(val)>0 else None
        fallback=200 if cl=='high_speed' else 120 if cl=='conventional' else 60
        cap=min(known or fallback,60 if cl in ('yard','siding','crossover') else 350)
        seconds+=3.6*info['meters']*abs(lo-hi)/cap
    plan=b[3]-a[4]; assert 0<seconds<plan
    timing.append(dict(pair=[a[1],b[1]],speed_cap_runtime_lower_bound_seconds=round(seconds,1),plan_seconds=plan,slack_seconds=round(plan-seconds,1)))
gates=[]
for (i,e,d,x,y),(j,f,di,a,z) in itertools.pairwise(full):
    if e==f and abs(y-a)<1e-7:continue
    l,r=edge(e),edge(f); end=l['to' if d else 'from']; start=r['from' if di else 'to']; assert end==start
    source,tags,degree=node(end); diamond=tags.get('railway')=='railway_crossing'
    if not(diamond or (degree>2 and tags.get('railway')!='switch' and l['source']!=r['source'])):continue
    incident=[]
    for id, in c.execute("select a.id from edge a cross join entity e on e.id=a.id where (a.from_node=?1 or a.to_node=?1) and e.kind='rail' and e.status='operating' order by a.id",[end]):
        u=edge(id);incident.append(dict(id=id,source=u['source'],version=u['version'],bearing=round(bearing(id,end),2)))
    gates.append(dict(legs=[i,j],node=end,source_node=source,raw_tags=tags,degree=degree,
                      incoming=[e,d,l['source']],outgoing=[f,di,r['source']],incident=incident,
                      reason='straight_source_diamond_blocked_by_editor' if diamond and l['source']==r['source'] else
                      'explicit_diamond_needs_route_proof' if diamond else 'unmarked_shared_node_needs_evidence'))
assert len(gates)==12
report=dict(scope='editor parity audit; approval false',formal_ready=False,graph=g['graph_sig'](),timing=timing,strict_gate_candidates=gates)
if len(sys.argv)>1:
    with Path(sys.argv[1]).open('x',encoding='utf8') as out:out.write(json.dumps(report,ensure_ascii=False,separators=(',',':'))+'\n')
print('timing',len(timing),'station/throat or source junctions to distinguish',len(gates),
      'minimum slack (s)',min(a['slack_seconds'] for a in timing),
      'arbitrary degree-4 cross not accepted',any(x['degree']==4 and x['reason']=='unmarked_shared_node_needs_evidence' and x['source_node']=='osm:node:1181991731' for x in gates))
