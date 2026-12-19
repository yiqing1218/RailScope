"""Generate candidate clips from named physical railway relations; never invent edges."""
from collections import defaultdict
from functools import lru_cache
from math import isfinite

class Scopes:
    def __init__(self, db, operating_edges):
        self.db=db
        self.operating=operating_edges

    @lru_cache(maxsize=65536)
    def lines_for_edge(self, edge):
        if edge not in self.operating:
            return frozenset()
        return frozenset(r[0] for r in self.db.execute("""
            select distinct e.id from line_member lm
              join entity e on e.id=lm.line_id
              join source_object so on so.ref=e.source_ref
            where lm.member_id=? and json_extract(so.tags,'$.route')='railway'
            """,(edge,)))

    @lru_cache(maxsize=96)
    def edges(self,line):
        return frozenset(row[0] for row in self.db.execute(
            'select member_id from line_member where line_id=?',(line,))
            if row[0] in self.operating)

    def shared(self,left,right):
        def union(anchors):
            return set().union(*(self.lines_for_edge(row[1]) for row in anchors))
        return sorted(union(left)&union(right))

def gate(path,points,a,b,distance):
    return (bool(path) and len({x[0] for x in path})==len(path) and len(points)>=2
            and isfinite(points[-1][2]) and 0<points[-1][2]<=1.7*distance(a,b)+6500
            and distance(a,points[0][:2])<=910 and distance(b,points[-1][:2])<=910)

def augment(graph,db,positions,rows,stops,options,validate,profile_of,joinable,solve,distance,budget,count,detail):
    scopes=Scopes(graph.db,graph.edges); pairs=defaultdict(int); sole=defaultdict(int); prefs=defaultdict(lambda:defaultdict(int))
    for rid,code,prior,_,n in rows:
        rs=stops[rid]
        if prior or len(rs)!=n or n<2 or any(None in (*positions[x[0]],*x[2:]) for x in rs):continue
        if any(x[2]>x[3] for x in rs) or any(x[3]>=y[2] or x[0]==y[0] for x,y in zip(rs,rs[1:])):continue
        p=profile_of(code); pattern=[(p,x[0],y[0]) for x,y in zip(rs,rs[1:])]
        variants=[options(*pair) for pair in pattern]
        gaps={i for i,o in enumerate(variants) if not o}
        for i,(left,right) in enumerate(zip(variants,variants[1:])):
            if left and right and not any(joinable(graph,x[1][-1],y[1][0]) for x in left for y in right):
                gaps.update([i,i+1])
        if not gaps and not solve(graph,variants):
            gaps.update(range(len(variants)))
        if len(gaps)>4:continue
        for i in gaps:
            key=pattern[i];pairs[key]+=1;sole[key]+=len(gaps)==1
            prev=[] if i==0 else [v[1][-1][:2] for v in variants[i-1]]
            following=[] if i+1>=len(variants) else [v[1][0][:2] for v in variants[i+1]]
            for d in set(prev or [None]):
                for a in set(following or [None]):prefs[key][d,a]+=1
    pool=defaultdict(list);tested=0
    for p,a,b in sorted(pairs,key=lambda p:(-sole[p],-pairs[p],p)):
        if tested>=budget:break
        k=p,a,b
        axy,bxy=positions[a],positions[b]
        left,right=graph.anchors(*axy,p),graph.anchors(*bxy,p)
        shared=scopes.shared(left,right)
        ls=sorted(shared,key=lambda line:(len(scopes.edges(line)),line))[:3]
        if not ls:continue
        contact=sorted(prefs[k],key=lambda x:(-prefs[k][x],repr(x)))[:2]
        tested+=1
        for line in ls:
            allowed=scopes.edges(line)
            for d,z in dict.fromkeys([(None,None),*contact]):
                if (d and d[0] not in allowed) or (z and z[0] not in allowed):continue
                path=graph.search(axy,bxy,p,extra_budget=False,allowed=allowed,single=False,departure=d,arrival=z)
                chosen=validate(None,p,path) if path else None
                pts=graph.geometry(chosen[1]) if chosen else []
                count['scoped_path_attempts']+=1
                if not chosen or not gate(chosen[1],pts,axy,bxy,distance) or not all(e[0] in allowed for e in chosen[1]):continue
                if chosen[1] in [x[1] for x in pool[k]]:continue
                pool[k].append(chosen)
                detail.append(dict(status='physical_relation_clip', profile=p,from_id=a,to_id=b,line=line,uses=pairs[k],only_gap=sole[k]))
                count['scoped_valid_clips']+=1
        if tested%25==0:print('Scoped topology',tested,'pairs;',count['scoped_valid_clips'],'clips',flush=True)
    count['scoped_station_pairs']=tested
    return dict(pool)
