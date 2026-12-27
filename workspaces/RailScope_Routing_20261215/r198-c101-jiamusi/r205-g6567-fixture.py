"""Native replay of one deterministic topology witness per dated run (not approval)."""
import pathlib,json
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf8').split('p=w/')[0])
from date_fixture import *
from all_faces import contact,Point
P=Path(__file__).resolve().parent
def main():
 doc=J(P/'R205-g6567-exact-national-stops.json')
 assert doc['summary']['graph']==graph_sig()
 q={'data':[dict(id='GTFS:'+d+':65000G656702',day=d[:4]+'-'+d[4:6]+'-'+d[6:],suzhou_seq=3,variants=[dict(doc['candidates'][0],legal_whole=True)]) for d in ('20261203','20261218')]}
 f=P/'r205-g6567-native';f.mkdir(exist_ok=False)
 report=[];cases=[]; gates=[]
 with opened(BASE) as b,opened(CAN) as g,sqlite3.connect(f/'research.sqlite') as t:
  c=Scoped(g,b,());gs,pf=sources(g)
  for ddl, in b.execute("select sql from sqlite_schema where type='table' and sql is not null and name not like 'sqlite_%'"):t.execute(ddl)
  t.execute('pragma foreign_keys=on')
  for p in b.execute('select * from meta'):put(t,'meta',p)
  for x in q['data']:
   full=[p for p in x['variants'] if p['legal_whole']]
   if not full:continue
   rid=x['id'];r=row(b,'run',rid);ss=stops(b,rid);s=x['suzhou_seq']
   m=sorted(full,key=lambda u:hash0(u['paths']))[0]
   routes=[tuple_path(p) for p in m['paths']]
   assert not any(c.edge(w[0]) for p in routes for w in p)
   merged=c.search.validate(routes)
   dur=[z[4]-a[5] for a,z in itertools.pairwise(ss)]
   assert merged and len(routes)+1==len(ss) and all(0<travel(c,p,r[2])<=t0 for p,t0 in zip(routes,dur,strict=True))
   H=[c.graph.geometry(p) for p in routes]
   holds=[]
   for j,z0 in enumerate(ss):
    A={(routes[j-1][-1][0],routes[j-1][-1][3])} if j else set()
    if j<len(routes):A.add((routes[j][0][0],routes[j][0][2]))
    out=[contact(g,gs,z0[2],e,ff) for e,ff in sorted(A)]
    if not all(u['positive'] for u in out):
     holds.append(dict(station=z0[2],seq=j,rows=[k for k in (j,j+1) if 1<=k<=len(routes)],clock=[z0[4],z0[5]],facts=out,blocking='other passenger contact needs classification or correction'))
   assert r[11] is None and len(holds)==1 and holds[0]['station']=='IOQ' and holds[0]['seq']==3
   raw=J(P/'R205-shenzhen-north-stop-osm.json')
   N=next(q for q in raw if q['node']==11832440176)
   A=(routes[2][-1][0],routes[2][-1][1],routes[2][-1][3]);B=tuple(routes[3][0][:3])
   assert A==B and gs(A[0])[0]=='osm:way:414560471' and 414560471 in N['canonical_ways']
   assert gs(A[0])[1].interpolate(A[2],normalized=True).distance(Point(*N['coords']))<1e-8
   assert len({e[0] for e in merged})==len(merged)
   archived=scan(*ARCHIVES[r[10]],{'65000G656702'})
   key='65000G656702'; assert (r[1].replace('-',''),archived[0][key]) in archived[1]
   assert sorted(archived[2][key])==[(v[1]+1,v[2],v[4],v[5]) for v in ss]
   holds=[]

   if r[12] in ('source_time_conflict','missing_or_conflicting_times'):holds.append(dict(station=ss[-1][2],seq=len(ss)-1,rows=[len(routes)],blocking='preserve source timing conflict until evidence is reconciled'))
   for z0 in ss:put(t,'station',row(b,'station',z0[2]))
   put(t,'source',row(b,'source',r[10]))
   parts=[]
   for (a,z),p,h0 in zip(itertools.pairwise(ss),routes,H,strict=True):
    key='r205:'+hash0([p,h0])[:24]
    t.execute('insert or ignore into leg(profile,origin,destination,edges,points) values(?,?,?,?,?)',(key,a[2],z[2],js(p),js(h0)))
    parts.append(t.execute('select id from leg where profile=? and origin=? and destination=?',(key,a[2],z[2])).fetchone()[0])
   cid='r205-'+hash0([merged,parts])[:24]
   put(t,'corridor',(cid,'mixed',js(merged),js(parts),sum(u[-1][2] for u in H),'automatic_reference','isolated candidates only; do not publish'))
   put(t,'run',(*r[:11],cid,'',*r[13:]))
   for z0 in ss:put(t,'stop',z0)
   samples=[]
   def motion(a,z,i,mode):
    for k in range(a//600,(z-1)//600+1) if z>a else ():
     put(t,'motion',(r[1],k,a,z,rid,i,mode))
   for (a,z),i,pp in zip(itertools.pairwise(ss),parts,H,strict=True):
    start,end=a[5],z[4]
    motion(a[4],start,i,1);motion(start,end,i,0)
    if a[4]<start:samples.append([(a[4]+start)//2,*pp[0][:2]])
    for f0 in (.08,.3,.5,.7,.92):
     v=start+int((end-start)*f0);samples.append([v,*along(pp,pp[-1][2]*(v-start)/(end-start))])
   motion(ss[-1][4],ss[-1][5],parts[-1],2)
   if ss[-1][4]<ss[-1][5]:samples.append([(ss[-1][4]+ss[-1][5])//2,*H[-1][-1][:2]])
   ordered=t.execute('select origin,destination from leg where id in ('+','.join('?' for _ in parts)+') order by id',parts).fetchall()
   assert ordered==[(a[2],z[2]) for a,z in itertools.pairwise(ss)]
   assert stops(t,rid)==ss
   cases.append(dict(id=rid,day=r[1],samples=samples,stops=len(ss),corridor=cid))
   report.append(dict(id=rid,code=r[2],day=r[1],variants=len(full),selected_for_replay_only=hash0(routes),station_seq=s,held=len(holds),old_formal=bool(r[11])))
   gates.append(dict(id=rid,code=r[2],day=r[1],unresolved=holds,preserve_every_other_row=True))
  assert t.execute('pragma quick_check').fetchone()==('ok',) and not t.execute('pragma foreign_key_check').fetchone()
 fileput(f/'cases.json',cases); Calendar=calendar_cases(f/'cases.json')
 # Same ID runs are operating-day-specific; wrong-day probes remain valid across this fixture.
 fileput(f/'calendar-cases.json',Calendar);fileput(f/'validation-rows.json',report);fileput(f/'remaining-ui-rows.json',gates)
 print('isolated witness paths',len(cases),sum(len(v['samples']) for v in cases),'held gate counts',[(r['code'],r['held']) for r in report],flush=True)
if __name__=='__main__':main()
