"""Read-only audit of dated reference corridors against crossing-only canonical nodes."""
import argparse
import collections
import json
import sqlite3
from contextlib import closing
from itertools import pairwise
from pathlib import Path

EPS=1e-7

def violations(clips, index):
    """Crossing transitions only, not a substitute for full route verification.

    index entries are (canonical node, source way, is canonical edge's to-node).
    Source-less or disconnected turns are no proof either way in this audit.
    """
    hits=[]
    clips=(p for p in clips if abs(p[3]-p[2])>EPS)
    for step,(a,b) in enumerate(pairwise(clips),1):
        if a[0]==b[0] or a[0] not in index or b[0] not in index:
            continue
        if abs(a[3]-int(a[1]))>EPS or abs(b[2]-int(not b[1]))>EPS:
            continue
        for x,sa,ax in index[a[0]]:
            if ax!=a[1]:
                continue
            for y,sb,bx in index[b[0]]:
                if x==y and bx!=b[1] and sa and sb and sa!=sb:
                    hits.append(dict(step=step,node=x,edges=[a[0],b[0]],sources=[sa,sb]))
    return hits

def summarize(hits, refs):
    groups={}
    dated=collections.defaultdict(set)
    no_refs=0
    for cid, rows in hits.items():
        users=refs.get(cid,[])
        if not users:
            no_refs+=len(rows)
            continue
        for row in rows:
            key=(row['node'],*sorted(row['sources']))
            hold=groups.setdefault(key,{'corridors':set(),'runs':set(),'transitions':0})
            hold['corridors'].add(cid)
            hold['transitions']+=1
            for rid,day,code in users:
                hold['runs'].add((rid,day,code))
                dated[day].add(rid)
    group_list=[dict(node=k[0],source_ways=list(k[1:]),corridors=sorted(q['corridors']),runs=sorted(q['runs']),transitions=q['transitions']) for k,q in groups.items()]
    group_list.sort(key=lambda q:(-len(q['runs']),q['node'],q['source_ways']))
    return dict(total_violations=sum(map(len,hits.values())),affected_runs=sum(map(len,dated.values())),
                by_day={d:len(ids) for d,ids in sorted(dated.items())},shared_causes=len(groups),
                archived_unreferenced_hits=no_refs,groups=group_list)

def get_index(g):
    sql="""WITH diamond AS MATERIALIZED(
      SELECT n.id,s.ref FROM node n JOIN source_object s ON s.ref=n.source_ref
      WHERE n.network='rail' AND json_extract(s.tags,'$.railway')='railway_crossing'
    )
    SELECT d.id,d.ref,t.id,e.source_ref,0 FROM diamond d
      JOIN edge t ON t.from_node=d.id JOIN entity e ON e.id=t.id
    UNION ALL
    SELECT d.id,d.ref,t.id,e.source_ref,1 FROM diamond d
      JOIN edge t ON t.to_node=d.id JOIN entity e ON e.id=t.id"""
    index=collections.defaultdict(list)
    labels={}
    for node,source,edge,way,pos in g.execute(sql):
        index[edge].append((node,way,bool(pos)))
        labels[node]=source
    return dict(index),labels

def ro(path):
    return closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True))

def audit(db, canon, days, source_node=None):
    with ro(canon) as g,ro(db) as r:
        index,labels=get_index(g)
        if source_node:
            selected={k for k,s in labels.items() if s==source_node}
            if not selected:
                raise ValueError('source_node is not a crossing in this graph version')
            index={e:[row for row in v if row[0] in selected]
                   for e,v in index.items() if any(row[0] in selected for row in v)}
            labels={k:labels[k] for k in selected}
        q=','.join('?' for _ in days)
        refs=collections.defaultdict(list)
        for cid,rid,day,code in r.execute(f"""SELECT corridor,id,day,code FROM run
                      WHERE day IN ({q}) AND record='dated_plan' AND corridor IS NOT NULL
                      ORDER BY day,id""",days):
            refs[cid].append((rid,day,code))
        results={}
        indexed_strings=tuple(index)
        # For one node a text prefilter is cheap; preserve traversal order in the decoded path.
        for count,cid in enumerate(refs,1):
            row=r.execute('SELECT edges FROM corridor WHERE id=?', (cid,)).fetchone()
            if not row:
                raise ValueError('dangling corridor reference: '+cid)
            if source_node and not any(e in row[0] for e in indexed_strings):
                continue
            rows=violations(json.loads(row[0]),index)
            if rows:
                results[cid]=rows
            if count%1000==0:
                print(f'checked {count} distinct dated corridors',flush=True)
        report=summarize(results,refs)
        report.update(days=days, formal_corridors_checked=len(refs), candidate_infra_nodes=len(labels),
                      source_nodes={q['node']:labels[q['node']] for q in report['groups']},violations=results,
                      scope='current graph crossing-only, no claim about other errors or actual dispatch')
        return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--research',type=Path,required=True)
    p.add_argument('--canonical',type=Path,required=True)
    p.add_argument('--day',action='append',required=True)
    p.add_argument('--source-node')
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    report=audit(a.research,a.canonical,a.day,a.source_node)
    with a.out.open('x',encoding='utf-8') as f:
        json.dump(report,f,ensure_ascii=False,separators=(',',':'))
    print(json.dumps({k:report[k] for k in ('formal_corridors_checked','candidate_infra_nodes','shared_causes','affected_runs','total_violations','by_day')},ensure_ascii=False),flush=True)

if __name__=='__main__':
    main()
