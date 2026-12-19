import unittest
from station_turn_debt import minimum_turn_debt
def tr(a,b,n=10,c='conventional',f=True,r=False):
 return a,b,n,c,f,r
class TurnDebtTest(unittest.TestCase):
 def setUp(self):
  self.K={'a':tr(0,1),'b':tr(1,2,2,'yard'),'c':tr(2,3),'d':tr(1,4,20),'e':tr(4,2,20)}
  self.A={1:[(2,'b',True),(4,'d',True)],2:[(3,'c',True)],4:[(2,'e',True)]}
 def calc(self,rule=lambda n,l,r:True):
  return minimum_turn_debt(self.K,self.A,rule,('a',True,.4),('c',True,.6))
 def test_avoid_yard_even_if_shorter(self):
  score,x=self.calc()
  self.assertEqual((0,0,52),score)
  self.assertEqual(['a','d','e','c'],[e for e,_ in x])
 def test_one_forbidden_turn_not_classification(self):
  self.A[1]=[(2,'b',True)]
  score,_=self.calc(lambda n,l,r:n!=1)
  self.assertEqual((1,1,14),score)
 def test_missing_direction_never_relaxed(self):
  self.A[1]=[(2,'b',True)]
  self.K['b']=tr(1,2,f=False,r=True)
  self.assertIsNone(self.calc())
 def test_wrong_node_does_not_create_join(self):
  self.A[1]=[(3,'b',True)]
  self.assertIsNone(self.calc())
 def test_two_denied_turns(self):
  self.A[1]=[(2,'b',True)]
  score,_=self.calc(lambda n,l,r:False)
  self.assertEqual((2,1,14),score)
 def test_same_track_partial_clip(self):
  score,p=minimum_turn_debt(self.K,self.A,lambda *_:False,('a',True,.2),('a',True,.6))
  self.assertAlmostEqual(score[-1],4)
  self.assertEqual(p,[('a',True)])
if __name__=='__main__':unittest.main()
