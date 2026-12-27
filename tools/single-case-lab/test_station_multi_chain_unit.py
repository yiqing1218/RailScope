import unittest
from station_multi_chain import candidate_chains
class Directed:
 def __init__(self):
  self.data={'seed':('a','b',10,40),'mid':('b','c',10,40),'tail':('c','d',10,40),'off':('x','y',10,40)}
 def track(self,e,d):return self.data.get(e) if d else None
 def arcs(self,n):return [(e,t[0]==n) for e,t in self.data.items() if n in t[:2]]
 def transfer(self,a,b,n):return a!=b and self.data[a][1]==n and self.data[b][0]==n
 def metrics(self,c,t):return all(z[1] and 0<=z[2]<z[3]<=1 for z in c) and all(self.transfer(a[0],b[0],self.data[a[0]][1]) for a,b in zip(c,c[1:]))
def proposal(cs):return {'legs':[{'clips':z} for z in cs]}
def verdict(n):return {'legs':[{'index':i,'strict':True,'scheduled_seconds':20} for i in range(n)]}
def w(i,upper=(),lower=()):return dict(leg=i,upper=[{'cut':k} for k in upper],lower=[{'cut':k} for k in lower])
class MultiStation(unittest.TestCase):
 def test_two_leg_forward_cut_propagation(self):
  p=proposal([[['seed',True,0,.5]],[['off',True,0,.5]],[['off',True,.5,1],['tail',True,0,.5]]])
  windows=[w(1,lower=[('mid',True,.5)]),w(2)]
  first,last,paths,trace=next(candidate_chains(Directed(),p,verdict(3),windows,1))
  self.assertEqual((first,last),(1,2))
  self.assertEqual(paths[0][0],['seed',True,.5,1.])
  self.assertEqual(paths[0][-1],['mid',True,0.,.5])
  self.assertEqual(paths[1][0],['mid',True,.5,1.])
  self.assertEqual(paths[1][-1],['tail',True,0.,.5])
  self.assertFalse(trace[0]['original_end_reachable'])
 def test_backward_cut_propagation_without_reversing_train_direction(self):
  p=proposal([[['seed',True,.5,1],['off',True,0,.5]],[['off',True,.5,1]],[['tail',True,.5,1]]])
  windows=[w(0),w(1,upper=[('mid',True,.5)])]
  candidates=list(candidate_chains(Directed(),p,verdict(3),windows,2))
  first,last,paths,trace=next(x for x in candidates if x[3][0]['backward'])
  self.assertEqual((first,last),(0,1))
  self.assertEqual(paths[0][0],['seed',True,.5,1.])
  self.assertEqual(paths[0][-1],['mid',True,0.,.5])
  self.assertEqual(paths[1][0],['mid',True,.5,1.])
  self.assertEqual(paths[1][-1],['tail',True,0.,.5])
 def test_failed_leg_or_unreachable_candidate_not_authorized(self):
  p=proposal([[['seed',True,0,.5]],[['off',True,0,.5]]])
  v=verdict(2);v['legs'][1]['strict']=False
  self.assertEqual(list(candidate_chains(Directed(),p,v,[],1)),[])
  self.assertEqual(list(candidate_chains(Directed(),p,verdict(2),[],1)),[])
if __name__=='__main__':unittest.main()
