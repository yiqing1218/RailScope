from pathlib import Path
P=Path(__file__).parent
f=P/'r182-g7503-inject-tail.py'
s=f.read_text('utf-8-sig')
s=s.replace('r182-g7503-exact-tail','r183-g7594-exact-core').replace('r181-g7503-hangtai.json','r182-g7594-ningan-same-port.json')
s=s.replace('"CODES=(\'G7503\',)"','"CODES=(\'G7594\',)"')
exec(compile(s,str(f),'exec'),{'__file__':__file__})
