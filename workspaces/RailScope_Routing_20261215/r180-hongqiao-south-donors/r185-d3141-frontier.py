import pathlib
P=pathlib.Path(__file__).parent
s=(P/'r184-inject-southeast.py').read_text('utf-8-sig')
s=s.replace("exec(compile(s,str(f),'exec'),{'__file__':__file__})","""s=s.replace("exec(compile(S,str(P/'r180-dated-donor-stitch.py'),'exec'),{'__file__':__file__})", "S=S.replace('r184-D3141-exact-core','r185-d3141-frontier-detail')\\nS=S.replace('from functools import lru_cache','from functools import lru_cache\\\\nfrom r185_frontier_explain import dp')\\nexec(compile(S,str(P/'r180-dated-donor-stitch.py'),'exec'),{'__file__':__file__})")
exec(compile(s,str(f),'exec'),{'__file__':__file__})
""")
exec(compile(s,str(P/'r184-inject-southeast.py'),'exec'),{'__file__':__file__})
