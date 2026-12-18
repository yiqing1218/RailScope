import unittest
from directed_port_witnesses import directed_port_witnesses as search
def k(a,b,l=10,f=True,r=True):return (a,b,l,'conventional',f,r)
class DirectedPortTests(unittest.TestCase):
 def setUp(self):
  self.K={'in':k('a','b'),'illegal':k('b','c',2),'v':k('b','s',15),'w':k('s','c',20),'out':k('c','d')}
  self.A={'b':[('c','illegal',True),('s','v',True)],'s':[('c','w',True)],'c':[('d','out',True)]}
 def go(self, permitted, start=('in',True,.5), ends=(('out',True,.6),)):
  return search(self.K,self.A,permitted,start,ends)[0]
 def test_diamond_turn_does_not_create_cross_track_path(self):
  t=lambda n,l,r:not(n=='b' and r[0]=='illegal')
  end=('out',True,.6)
  d,path=self.go(t)[end]
  self.assertEqual(d,46)
  self.assertEqual([p[0] for p in path],['in','v','w','out'])
  self.assertEqual(path[0],('in',True,.5,1))
  self.assertEqual(path[-1],('out',True,0,.6))
 def test_reverse_unavailable_despite_stale_adjacency(self):
  self.K['v']=k('b','s',15,False)
  self.assertFalse(self.go(lambda n,l,r:r[0]!='illegal'))
 def test_no_turn_no_path(self):
  self.assertFalse(self.go(lambda n,l,r:False))
 def test_in_one_track_does_not_require_turn(self):
  p=('in',True,.9)
  d,path=self.go(lambda n,l,r:False,ends=[p])[p]
  self.assertAlmostEqual(d,4)
  self.assertEqual(path,(('in',True,.5,.9),))
 def test_no_u_turn_on_same_track_without_physically_legal_arc(self):
  self.assertFalse(self.go(lambda n,l,r:False,ends=[('in',False,.3)]))
 def test_points_on_different_tracks_never_alias(self):
  d=self.go(lambda n,l,r:True,ends=[('v',True,.4),('out',True,.6)])
  self.assertEqual(set(d),{('v',True,.4),('out',True,.6)})
 def test_undirected_adjacency_not_used_for_forbidden_endpoint_direction(self):
  self.K['out']=k('c','d',10,False)
  self.assertFalse(self.go(lambda n,l,r:True))
 def test_stale_adjacency_cannot_connect_unrelated_nodes(self):
  self.A['b']=[('c','v',True)]
  self.assertFalse(self.go(lambda n,l,r:True))
if __name__=='__main__':unittest.main()
