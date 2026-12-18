"""Compute the fewest denied turns in a scoped diagnostic graph.

The supplied graph may include explicitly selected counterfactual classes.
Directions still hold. Optimize lexicographically by denied turns, yard
traversals, and track length. Never publish this witness as an admitted route.
"""
from heapq import heappop, heappush

def minimum_turn_debt(K,A,permits_turn,start,end):
 """Classify a graph diagnostic, not an admitted route. Inputs are directed clips."""
 def valid(s):
  e,d,f=s;return e in K and 0<f<1 and K[e][4 if d else 5]
 if not valid(start) or not valid(end):return None
 def target(clip):e,d,f=clip;return K[e][int(not d)]
 def advance(n,e,d,f,g,prior):
  k=K[e];allowed=permits_turn(n,prior,(e,d))
  weight=k[2]*abs(g-f)
  return (int(not allowed),int(k[3]=='yard'),weight)
 e,d,f=start;x,j,q=end
 if e==x and d==j and (q>f)==d and abs(q-f)>1e-8:
  return (0,int(K[e][3]=='yard'),K[e][2]*abs(q-f)),[(e,d)]
 u=(K[e][int(d)],e,d);D={u:(0,int(K[e][3]=='yard'),K[e][2]*abs(f-int(d)))};H=[(D[u],u)];p={};best=None
 N=target(end)
 def plus(l,r):return tuple(a+b for a,b in zip(l,r))
 while H:
  F,k=heappop(H)
  if F!=D[k]:continue
  if best and F>=best[0]:break
  n,s,v=k
  if n==N:
   val=plus(F,advance(n,x,j,int(not j),q,(s,v)))
   if best is None or val<best[0]:best=(val,k)
  for z,a,b in A.get(n,()):
   if s==a or a not in K or not K[a][4 if b else 5] or K[a][int(not b)]!=n or K[a][int(b)]!=z:continue
   branch=z,a,b;R=plus(F,advance(n,a,b,int(not b),int(b),(s,v)))
   if branch not in D or R<D[branch]:
    D[branch]=R;p[branch]=k;heappush(H,(R,branch))
 if not best:return None
 F,k=best;X=[(x,j)]
 while k!=u:
  _,s,v=k;X.append((s,v));k=p[k]
 X.append((e,d));X.reverse()
 return F,X
