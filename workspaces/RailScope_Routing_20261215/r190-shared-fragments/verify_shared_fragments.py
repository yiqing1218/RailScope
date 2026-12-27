"""Conservative common-fragment audit for already published RailScope corridors."""
import pathlib,json,sqlite3,sys,difflib,itertools,hashlib,collections,math
ROOT=pathlib.Path(r'D:\RailScope')
W=ROOT/'workspaces'/'RailScope_Routing_20261215'
P=pathlib.Path(__file__).resolve().parent
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
def norm(items):
    out=[]
    for e,d,a,b in items:
        if abs(a-b)<1e-8:continue
        if out and out[-1][:2]==(e,d) and abs(out[-1][3]-a)<1e-8:out[-1]=(e,d,out[-1][2],b)
        else:out.append((e,d,a,b))
    return out
def split_blocks(a,b):
    return [v for v in difflib.SequenceMatcher(None,a,b,autojunk=False).get_matching_blocks() if v.size]
def matched(path_a,path_b,scope):
    for m in split_blocks(path_a,path_b):
        p=path_a[m.a:m.a+m.size]
        assert p==path_b[m.b:m.b+m.size]
        h=hashlib.sha256(json.dumps([scope,p],separators=(',',':')).encode()).hexdigest()
        yield m,p,h
assert not split_blocks([('rail',True,0,1)],[('rail',False,1,0)])
assert not split_blocks([('rail',True,0,.5)],[('rail',True,.5,1)])
assert norm([('a',True,0,.5),('a',True,.5,1)])==[('a',True,0,1)]
assert [r[2] for r in matched([('rail',True,0,1)],[('rail',True,0,1)],'v1')]!=[r[2] for r in matched([('rail',True,0,1)],[('rail',True,0,1)],'v2')]
DAY='2026-12-03'
groups=[('G7027','G7101'),('G7029','G7101'),('G7001','G7101'),('G7001','G7003'),('G7027','G7028')]
out=dict(day=DAY,graph=graph_sig(),examples=[],shared_fragments={},formal_writes=0)
def run(b,code):
    a=b.execute("select r.id,r.code,r.origin,r.destination,r.departure,r.arrival,c.id,c.source,c.edges from run r join corridor c on c.id=r.corridor where r.day=? and r.code=? and r.record='dated_plan'",(DAY,code)).fetchall()
    if len(a)!=1:return None
    v=a[0]; assert '模拟' not in v[7]
    return dict(id=v[0],code=v[1],origin=v[2],destination=v[3],departure=v[4],arrival=v[5],corridor=v[6],source=v[7]),norm(json.loads(v[8]))
with opened(BASE) as b,opened(CAN) as g:
    c=Scoped(g,b,());gs,_=sources(g)
    for ac,bc in groups:
        A=run(b,ac);B=run(b,bc)
        if not A or not B:continue
        a,L=A;b0,R=B
        exact=[]
        for m,p,h in matched(L,R,out['graph']):
            if any(c.edge(e) for e,*_ in p):continue
            if not c.search.validate([p]):continue
            meters=sum(c.graph.edges[e][2]*abs(z-s) for e,d,s,z in p)
            if meters<500:continue
            record=out['shared_fragments'].setdefault(h,dict(graph=out['graph'],start=p[0],end=p[-1],signed_clips=p,meters=meters,
                anchors=[list(gs(p[0][0])[1].interpolate(p[0][2],normalized=True).coords)[0],list(gs(p[-1][0])[1].interpolate(p[-1][3],normalized=True).coords)[0]],
                solid_owner_count=0,owners={}))
            record['owners'][a['id']]=dict(run=a,position=[m.a,m.a+m.size])
            record['owners'][b0['id']]=dict(run=b0,position=[m.b,m.b+m.size])
            record['solid_owner_count']=len(record['owners'])
            exact.append(dict(key=h,track_count=len(p),meters=meters,start=p[0],end=p[-1],coverage=[m.size/len(L),m.size/len(R)]))
        out['examples'].append(dict(a=a,b=b0,shared=sorted(exact,key=lambda x:-x['meters'])))
        print(ac,bc,len(exact),[(x['track_count'],round(x['meters']/1000,2)) for x in sorted(exact,key=lambda x:-x['meters'])[:3]],flush=True)
assert out['examples'][0]['shared'][0]['track_count']==326
assert out['examples'][0]['shared'][0]['key']==out['examples'][1]['shared'][0]['key']
assert out['shared_fragments'][out['examples'][0]['shared'][0]['key']]['solid_owner_count']>=3
(P/'r190-formal-overlap-proof.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
