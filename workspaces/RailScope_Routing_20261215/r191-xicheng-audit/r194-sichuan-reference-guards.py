"""Scope canonical dependencies before staging the R193 Sichuan map revision."""
import collections,json,sqlite3
from contextlib import closing
from pathlib import Path
P=Path(__file__).resolve().parent
root=P.parents[2]/"data/processed/railscope-next"
ways=(318079424,1555163356,1501629753,1377716972,1575082248,1573958563,1573958552)

def open_ro(p):
 return closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True))
with open_ro(root/"packs/china-osm-202609-v3/canonical.sqlite") as c,open_ro(root/"research/research.sqlite") as b:
 b.execute("pragma query_only=on")
 way_edges={way:[x[0] for x in c.execute("select e.id from entity e join edge d on d.id=e.id where e.source_ref=?",
                                        ("osm:way:"+str(way),))] for way in ways}
 edge_to_way={edge:way for way,edges in way_edges.items() for edge in edges}
 hit=collections.defaultdict(set)
 def classify(serialized):
  return {edge_to_way[seg[0]] for seg in json.loads(serialized) if seg[0] in edge_to_way}
 for cid,edges in b.execute("select id,edges from corridor"):
  for w in classify(edges):hit[w].add(cid)
 leg=collections.defaultdict(list)
 for lid,profile,o,z,edges in b.execute("select id,profile,origin,destination,edges from leg"):
  for w in classify(edges):leg[w].append([lid,profile,o,z])
 counts={}
 for w,cids in hit.items():
  args=sorted(cids)
  result=b.execute("select day,count(*),count(distinct code) from run where record='dated_plan' and corridor in ("+
                   ",".join("?" for _ in args)+") group by day order by day",args).fetchall()
  counts[w]=result
 union=sorted(set().union(*hit.values()))
 union_rows=b.execute("select day,count(*) from run where record='dated_plan' and corridor in ("+"," .join("?" for _ in union)+") group by day order by day",union).fetchall() if union else []
 doc={"union_distinct_corridors":len(union),"union_dated_runs":union_rows,"scope":"named R193 osm reference guards; not whole impact of future map patch",
      "ways":{str(w):dict(edges=es,references=len(hit[w]),legs=leg[w],dated_runs=counts.get(w,[])) for w,es in way_edges.items()},
      "formal":b.execute("select day,count(*),count(corridor) from run where day in ('2026-12-03','2026-12-18') and record='dated_plan' group by day").fetchall()}
 out=P/"R194-sichuan-reference-guards.json"
 out.write_text(json.dumps(doc,ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
 print(json.dumps({w:(len(x["edges"]),x["references"],len(x["legs"]),sum(d[1] for d in x["dated_runs"])) for w,x in doc["ways"].items()}))
 print(doc["formal"])
