import collections,json,itertools,runpy
from pathlib import Path
P=Path(__file__).resolve().parent; G=runpy.run_path(str(P/'apply-dated-reuse.py')); globals().update({k:G[k] for k in ('opened','BASE','CAN','Scoped','graph_sig','calls','run','js')})
from frontier_exact import travel
C='205bfdcce0ca955e1d26bbe92c2506c0';R='GTFS:20261203:240000G30140';T='GTFS:20261218:240000G30140'
with opened(BASE) as b,opened(CAN) as c:
 co=b.execute('select parts,meters,verification,source from corridor where id=?',[C]).fetchone()
 S=Scoped(c,b,()); ss=calls(b,R)
 def get(e):
  L=[tuple(q) for q in json.loads(e) if abs(q[2]-q[3])>1e-8]
  skip=[S.edge(q[0]) for q in L]; ok=not any(skip)
  fine=bool(S.search.validate([L])) if ok else False
  seconds=travel(S,L,'G301') if ok else None
  return L,fine,seconds
 x=next(x for x in json.loads((P/'R202-diamond-bypass-secondary.json').read_text('utf8'))['results'] if x.get('example')=='G301')
 good=next(y['whole_leg'] for y in x['candidates'] if y['whole_leg'])
 good=list(map(tuple,good))
 for q in good: S.edge(q[0])
 tsec=travel(S,good,'G301')
 first=[]
 for i,p,e in b.execute('select id,profile,edges from leg where origin=? and destination=?',(ss[0][1],ss[1][1])):
  L,ok,seconds=get(e)
  first.append(dict(leg=i,profile=p,clips=len(L),valid=ok,joined_to_validated_bxp_departure=bool(S.search.validate([L,good])) if ok else False,lower_bound_s=seconds,end=L[-1]))
 archived=[]; onward=[good]
 for j,(i,(a,z)) in enumerate(zip(json.loads(co[0]),itertools.pairwise(ss))):
  e=b.execute('select edges from leg where id=?',[i]).fetchone()[0]; L,ok,sec=get(e)
  if j>=2:onward.append(L)
  lm=collections.Counter()
  for edge,f,u,v in L:
   for n,m in c.execute("select l.name,e.meters from line_member m cross join entity l on l.id=m.line_id cross join edge e on e.id=m.member_id where m.member_id=? and l.kind='line'",[edge]):lm[n]+=m*abs(v-u)
  archived.append(dict(i=j,id=i,stations=[a[1],z[1]],valid=ok,lower_bound_s=sec,timetable_s=z[3]-a[4],line_relation_overlap_km=[(n,round(m/1000,3)) for n,m in lm.most_common(9)]))
 crossings={}
 for node in ('8809676321','7785605256','7785605251'):
  crossings[node]=c.execute("select longitude,latitude from node where source_ref=? LIMIT 1",['osm:node:'+node]).fetchone()
 out=dict(run=[run(b,R),run(b,T)],equal_stops=ss==calls(b,T),stops=ss,quarantined_cid=C,
   archived=archived,onward_chain_valid=bool(S.search.validate(onward)),first_leg_catalog=first,crossings=crossings,validated_bypass=dict(lower_bound_s=tsec,departure_clip=good[0],station_pair=['BXP','SJP']),read_only=True)
 (P/'R208-g301-readonly.json').write_text(json.dumps(out,ensure_ascii=False,indent=1)+'\n',encoding='utf8')
 print('FIRST',[(q['leg'],q['valid'],q['joined_to_validated_bxp_departure'],q['end']) for q in first])
 print('ARCHIVE',*archived,sep='\n');print('ONWARD',out['onward_chain_valid'])
 print('bypass',out['validated_bypass'],'crossings',crossings)
