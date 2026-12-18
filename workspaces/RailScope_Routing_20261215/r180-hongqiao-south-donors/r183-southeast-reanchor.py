from pathlib import Path
P=Path(__file__).parent
for code,nodes in [('G7585',['VHH','YGH','UPH','VRH']),('D3141',['XWS','HNS','JJS','XKS'])]:
 s=(P/'r181-hangtai-independent.py').read_text('utf-8-sig')
 s=s.replace("S=['TIU','UFH','TEU','VHH','WXU','YHU']",f"S={nodes!r}")
 s=s.replace("'杭台高速线'","'杭深线'").replace('G7503',code)
 s=s.replace('r181-g7503-hangtai.json','r183-southeast-direct.json') # parent replacement changed only uppercase texts
 s=s.replace("P/'r181-g7503-hangtai.json'",f"P/'r183-{code}-southeast-direct.json'")
 s=s.replace("r[2]=='TIU'","r[2]==S[0]")
 s=s.replace("assert [r[2] for r in ss[seq:]]==S","assert [r[2] for r in ss[seq:seq+len(S)]]==S")
 s=s.replace("itertools.pairwise(ss[seq:])","itertools.pairwise(ss[seq:seq+len(S)])")
 s=s.replace("P/'r183-southeast-direct.json'",f"P/'r183-{code}-southeast-direct.json'")
 print('CHECK',code,flush=True)
 exec(compile(s,str(P/'r181-hangtai-independent.py'),'exec'),{'__file__':__file__})
