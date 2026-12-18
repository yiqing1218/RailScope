from pathlib import Path
P=Path(__file__).parent
s=(P/'r181-hangtai-independent.py').read_text('utf-8-sig')
s=s.replace("S=['TIU','UFH','TEU','VHH','WXU','YHU']","S=['AQH','TJH','OMH']")
s=s.replace("tag.get('name')=='杭台高速线'","tag.get('name')=='宁安客专线'")
s=s.replace("r181-g7503-hangtai.json","r182-g7594-ningan-same-port.json").replace('G7503','G7594')
s=s.replace("r[2]=='TIU'","r[2]=='AQH'")
s=s.replace("assert [r[2] for r in ss[seq:]]==S","assert [r[2] for r in ss[seq:seq+len(S)]]==S")
s=s.replace("itertools.pairwise(ss[seq:])","itertools.pairwise(ss[seq:seq+len(S)])")
s=s.replace("mn.most_common(1)[0][0]!='杭台高速线'","mn.most_common(1)[0][0]!='宁安客专线'")
s=s.replace("Budget(27000,36,140,64,.21)","Budget(47000,50,180,70,.37)")
# minimum bounds include the bend of the railway south of the Yangtze before Tongling.
s=s.replace("min(y)-.055","min(y)-.16")
exec(compile(s,str(P/'r181-hangtai-independent.py'),'exec'),{'__file__':__file__})
