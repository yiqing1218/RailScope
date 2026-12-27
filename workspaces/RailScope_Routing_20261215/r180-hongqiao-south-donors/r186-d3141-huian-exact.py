from pathlib import Path
P=Path(__file__).parent
s=(P/'r180-dated-donor-stitch.py').read_text('utf-8-sig')
s=s.replace('P=pathlib.Path(__file__).parent','ROOT=pathlib.Path(__file__).parent\nP=ROOT/"r186-D3141-exact-huian";P.mkdir(exist_ok=True)\nT=json.loads((ROOT/"r183-D3141-southeast-direct.json").read_text("utf8"))')
s=s.replace("CODES=('G7585','G7594','D3141','G7503')","CODES=('D3141',)").replace('and code in (?,?,?,?)','and code in (?)')
a="   good=[p for p in options.values()"
b="""   assert T['graph']==scope and [rid,day] in T['day_scope']
   for record in T['tiers']['physical_only']['segments']:
    if [record.get('a'),record.get('z')]==list(st) and record.get('duration')==tm:
     for path in record.get('paths',[]):
      t=tuple(map(tuple,path))
      if admitted(t) and 0<travel(c,t,code)<=tm:options.setdefault(canon(t),t)
   if st==('XWS','HNS'):
    tail=next(d for d in T['tiers']['physical_only']['segments'] if [d['a'],d['z']]==['HNS','JJS'])
    assert ss[i+2][2]=='JJS' and tail['duration']==ss[i+2][4]-ss[i+1][5]
    for q0 in list(options.values()):
     e,d,a0,z0=q0[-1]
     for p in tail['paths']:
      en,dn,f,_=p[0]
      if (e,d)!=(en,dn) or not (a0<f<z0 if d else a0>f>z0):continue
      t=q0[:-1]+((e,d,a0,f),)
      if admitted(t) and 0<travel(c,t,code)<=tm and c.search.compatible(t[-1],p[0]):
       options.setdefault(canon(t),t)
   good=[p for p in options.values()"""
assert s.count(a)==1
s=s.replace(a,b)
exec(compile(s,str(P/'r180-dated-donor-stitch.py'),'exec'),{'__file__':__file__})
