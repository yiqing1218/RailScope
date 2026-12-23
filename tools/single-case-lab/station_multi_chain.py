"""Bounded multi-stop search. Candidate only; the caller must run native whole-train validation."""
from wide_joint_frontier import Reach

def cut(c,arrival):
    return (c[0],bool(c[1]),float(c[3 if arrival else 2]))

def candidate_chains(graph,proposal,verdict,windows,seam,max_legs=3,max_states=100000):
    legs=[x['clips'] for x in proposal['legs']]
    if not 0<seam<len(legs) or not all(legs) or not all(x['strict'] for x in verdict['legs']):
        return
    by={x['leg']:x for x in windows}
    seconds={x['index']:x['scheduled_seconds'] for x in verdict['legs']}
    # A fresh candidate is searched only within booked time and authentic station cuts.
    # Keep one already-verified outer boundary fixed; after each extra stop, try
    # rejoining the old route. No newer path is authorized by this generator.
    for back in (False,True):
        if back:
            fixed=cut(legs[seam][0],False)
            indices=range(seam-1,max(-1,seam-1-max_legs),-1)
        else:
            fixed=cut(legs[seam-1][-1],True)
            indices=range(seam,min(len(legs),seam+max_legs))
        state={fixed:[]}
        trace=[]
        for i in indices:
            if not seconds.get(i) or seconds[i]<=0:break
            original=cut(legs[i][0 if back else -1],not back)
            candidates={original}
            for z in by.get(i,{}).get('upper' if back else 'lower',[]):
                c=z.get('cut')
                if c and len(c)==3:candidates.add((c[0],bool(c[1]),float(c[2])))
            r=Reach(graph,{k:k for k in state},seconds[i],back=back,limit=max_states)
            nxt={}
            for k in sorted(candidates):
                found=r.path(k)
                if found:
                    path,source=found
                    nxt[k]=[path]+state[source] if back else state[source]+[path]
            trace.append(dict(leg=i,backward=back,start_cuts=len(state),visited=len(r.visited),end_cuts=len(nxt),original_end_reachable=original in nxt,limited=r.limited))
            if original in nxt:
                first,last=(i,seam-1) if back else (seam,i)
                yield first,last,nxt[original],trace.copy()
            if not nxt:break
            state=nxt
