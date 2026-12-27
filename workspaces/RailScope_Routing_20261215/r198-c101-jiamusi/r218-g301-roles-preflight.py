"""Generate the precise passenger-berth/approach approval input for G301, never a permission grant."""
import collections,json,runpy,sys
from pathlib import Path
P=Path(__file__).resolve().parent
g=runpy.run_path(str(P/'apply-dated-reuse.py')); c=g['opened'](g['CAN']); base=g['opened'](g['BASE'])
from frontier_exact import sources,contact
gs,_=sources(c)
fixture=P/'r218-g301-preview-verified'; db=g['opened'](fixture/'research.sqlite')
manifest=json.loads((fixture/'receipt.json').read_text('utf8'))
assert manifest['graph']==g['graph_sig']()
id='GTFS:20261203:240000G30140'
dated_ids=[id,id.replace('20261203','20261218')]
st=g['calls'](base,id); assert len(st)==9 and st==g['calls'](base,dated_ids[1])
co=db.execute("select parts from corridor").fetchone()[0]
paths=[json.loads(db.execute('select edges from leg where id=?',[i]).fetchone()[0]) for i in json.loads(co)]
ends=[(p[0][0],p[0][2]) for p in paths]+[(paths[-1][-1][0],paths[-1][-1][3])]
faces={}
for s,(e,f) in zip(st,ends,strict=True):
    nc=contact(c,gs,s[1],e,f); assert len(nc['positive'])>=1
    assert not any(x['blockers'] for x in nc['faces'] if x['platform'] in nc['positive'])
    faces[s[1]]=nc
groups=collections.defaultdict(list); roles=set(); seg_coords=[]
for i,p in enumerate(paths):
    items=[]; offset=0.
    for ed,d,a,z in p:
        info=c.execute('''select x.class,x.status,x.source_ref,o.source_version,o.tags,e.from_node,e.to_node,e.meters,e.forward,e.reverse
          from entity x join edge e on e.id=x.id join source_object o on o.ref=x.source_ref where x.id=?''',[ed]).fetchone()
        cl,status,raw,rev,tags,n1,n2,m,fwd,back=info
        assert status=='operating' and (fwd if d else back)
        width=m*abs(a-z)
        start,end=(n1,n2) if d else (n2,n1)
        items.append(dict(id=ed,direction=d,fractions=[a,z],distance=[offset,offset+width],
                  road=[start,end],source_ref=raw,source_version=rev,class_raw=cl,source_tags=json.loads(tags)))
        offset+=width
    seg_coords.append(items)
    for row in items:
        cl=row['class_raw']
        if cl not in ('siding','yard'):continue
        assert row['source_tags'].get('railway')=='rail' and not row['source_tags'].get('freight')=='only'
        a,z=row['distance']
        station,distance=(st[i][1],z) if z<=offset-a else (st[i+1][1],offset-a)
        assert distance<=1200,(row['id'],station,distance)
        assert (station,row['id']) not in roles or faces[station]['edge']==row['id'],row
        roles.add((station,row['id']))
        row.update(station=station,leg=i,outer_distance_to_passenger_stop_m=distance,
                   role='passenger_berth' if row['id']==faces[station]['edge'] else 'passenger_approach')
        groups[station].append(row)
assert set(groups)=={'BJP','SJP','OYN','CWQ'} and len(roles)==20,(set(groups),len(roles))
for station,rows in groups.items():
    # Preserve the complete contiguous signed witness from the approved outermost approach to the stop.
    for x in rows:
        i=x['leg']; j=int(st[i+1][1]==station)
        p=seg_coords[i]
        m=next(m for m,r in enumerate(p) if r['id']==x['id'])
        part=p[m:] if j else p[:m+1]
        x['witness_to_stop']=[[r['id'],r['direction'],r['fractions']] for r in part]
result=dict(read_only=True,approval=False,graph_sha256=manifest['graph'],dated_runs=dated_ids,
    station_groups={s:dict(platform_witness=faces[s],elements=rows) for s,rows in sorted(groups.items())})
if len(sys.argv)>1:
    with Path(sys.argv[1]).open('x',encoding='utf8') as out: out.write(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n')
print({k:len({r['id'] for r in v}) for k,v in groups.items()},'dated=',len(dated_ids),'distinct_roles=',len(roles))
