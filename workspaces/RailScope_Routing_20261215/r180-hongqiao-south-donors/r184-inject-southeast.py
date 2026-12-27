from pathlib import Path
import sys
P=Path(__file__).parent; code=sys.argv[1]; assert code in ('G7585','D3141')
f=P/'r182-g7503-inject-tail.py'
s=f.read_text('utf-8-sig')
s=s.replace('r182-g7503-exact-tail','r184-'+code+'-exact-core').replace('r181-g7503-hangtai.json','r183-'+code+'-southeast-direct.json')
s=s.replace('"CODES=(\'G7503\',)"',f'"CODES=(\'{code}\',)"')
exec(compile(s,str(f),'exec'),{'__file__':__file__})
