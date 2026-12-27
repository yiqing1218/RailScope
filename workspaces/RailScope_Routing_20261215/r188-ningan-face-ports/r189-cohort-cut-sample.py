import pathlib,json,collections,itertools,math
W=pathlib.Path(r'D:\RailScope\workspaces\RailScope_Routing_20261215')
P=pathlib.Path(__file__).parent
old=W/'r180-hongqiao-south-donors'
exec((W/'r149-hongan-acceptance'/'g7314_verify_final_two.py').read_text('utf-8-sig').split('plans={}')[0])
from frontier_exact import travel, row, actual_legs, getpath
from functools import lru_cache
FILE={'D3141':old/'r185-D3141-native','G7585':old/'r185-G7585-native','G7503':old/'r182-g7503-native','G7594':P/'r188-g7594-native'}
out={'graph':graph_sig(),'audit':[],'formal_writes':0}
with opened(BASE) as b,opened(CAN) as g:
 c=Scoped(g,b,()); gs,_=sources(g)
 @lru_cache(None)
 def ct(s,e,f):return contact(g,gs,s,e,f)
 for code,dr in FILE.items():
  gates=json.loads((dr/'remaining-ui-rows.json').read_text('utf8'))
  with opened(dr/'research.sqlite') as fixture:
   for h in gates:
    rid=h['id'];ss=stops(b,rid);s2=stops(fixture,rid);assert ss==s2
    L=[tuple(p) for p in getpath(fixture,actual_legs(fixture,rid,ss))]
    assert not any(c.edge(e) for p in L for e,*_ in p)
    assert c.search.validate(L)
    selected=[];seen=[]
    for hold in h['unresolved']:
     i=hold['seq'];st=hold['station']
     if not 0<i<len(L):continue
     a,z=L[i-1][-1],L[i][0]
     if a[:2]!=z[:2] or abs(a[3]-z[2])>1e-7:continue
     e,di=a[:2]
     u0,u1=sorted((a[2],z[3]))
     point=gs(e)[1].interpolate(a[3],normalized=True)
     m=c.graph.edges[e][2]
     if m<10:continue
     opts=[]
     for shift in [-140,-110,-80,-55,-35,-20,20,35,55,80,110,140]:
      f=round(a[3]+shift/m,8)
      if not u0+1e-6<f<u1-1e-6:continue
      tup=ct(st,e,f)
      if not tup['positive']:continue
      # Shift only stop cut, never change physical tracks or schedule.
      left=L[i-1][:-1]+((e,di,a[2],f),)
      right=((e,di,f,z[3]),)+L[i][1:]
      clocks=(ss[i][4]-ss[i-1][5],ss[i+1][4]-ss[i][5])
      tm=(travel(c,left,code),travel(c,right,code))
      if not c.search.validate([left,right]) or not all(0<t<=dt for t,dt in zip(tm,clocks)):continue
      opts.append(dict(shift_m=shift,proof=tup,seconds=tm,old_fraction=a[3]))
     seen.append(dict(seq=i,st=st,way=gs(e)[0],edge=e,passing=len(opts)))
     if opts:
      assert len({tuple(x['proof']['positive']) for x in opts})==1 # preserve ambiguity
      f=min(opts,key=lambda x:abs(x['shift_m']))['proof']['f']
      assert L[i-1][-1][:2]==L[i][0][:2]
      L[i-1]=L[i-1][:-1]+((e,di,a[2],f),)
      L[i]=((e,di,f,z[3]),)+L[i][1:]
      selected.append(dict(seq=i,station=st,rows=hold['rows'],options=opts,new_fraction=f))
    merged=c.search.validate(L);assert merged and len({r[0] for r in merged})==len(merged)
    assert all(0<travel(c,p,code)<=z[4]-a[5] for a,z,p in zip(ss,ss[1:],L))
    out['audit'].append(dict(id=rid,day=h['day'],code=code,tested=seen,changes=selected,reused_paths=L if selected else []))
    print(h['day'],code,len(seen),[(r['station'],r['new_fraction']) for r in selected],flush=True)
    (P/'R189-all-cohort-same-track-gates.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')),encoding='utf8')
