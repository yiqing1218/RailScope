from pathlib import Path
import sys
P=Path(__file__).parent
S=(P/'r180-dated-donor-stitch.py').read_text('utf-8-sig')
S=S.replace('P=pathlib.Path(__file__).parent','ROOT=pathlib.Path(__file__).parent\nP=ROOT/"r182-g7503-exact-tail";P.mkdir(exist_ok=True)\nT=json.loads((ROOT/"r181-g7503-hangtai.json").read_text("utf8"))')
S=S.replace("CODES=('G7585','G7594','D3141','G7503')","CODES=('G7503',)")
S=S.replace('and code in (?,?,?,?)','and code in (?)')
a="   good=[p for p in options.values()"
b="""   assert T['graph']==scope and [rid,day] in T['day_scope']
   for record in T['tiers']['physical_only']['segments']:
    if [record.get('a'),record.get('z')]==list(st) and record.get('duration')==tm:
     for path in record.get('paths',[]):
      t=tuple(map(tuple,path))
      if admitted(t) and 0<travel(c,t,code)<=tm:options.setdefault(canon(t),t)
   good=[p for p in options.values()"""
assert S.count(a)==1
S=S.replace(a,b)
S=S.replace("   for p in stage0['records']:","   for p in stage0['records']:")
exec(compile(S,str(P/'r180-dated-donor-stitch.py'),'exec'),{'__file__':__file__})
