import unittest
from station_joint_turn import supports_turn,reversal_ports,verified_joint_candidates
class Graph:
 def track(self,e,d):
  return e=='platform' or (e=='one-way' and d)
 def mainline(self,e):return e=='platform'
class FakeFront:
 def __init__(self,g,bounds,secs,back,limit):
  self.back=back;self.visited={1};self.limited=False
 def path(self,z):
  e,d,f=z
  if not self.back and d:return [[e,d,.05,f]],'left'
  if self.back and not d:return [[e,d,f,.05]],'right'
class JointTurnTests(unittest.TestCase):
 def test_station_turn_is_not_line_hairpin(self):
  g=Graph();a=('platform',True,.5)
  self.assertTrue(supports_turn(g,a,('platform',False,.5),600))
  for b,d in [(('platform',True,.5),600),(('platform',False,.51),600),(('different',False,.5),600),(('platform',False,.5),0)]:
   self.assertFalse(supports_turn(g,a,b,d))
  self.assertFalse(supports_turn(g,('one-way',True,.5),('one-way',False,.5),600))
  self.assertFalse(supports_turn(g,('platform',True,0),('platform',False,0),600))
 def test_pair_uses_reverse_departure_on_exact_berth(self):
  g=Graph()
  x,n=verified_joint_candidates(g,[(('left',True,.3),'lb')],[(('right',True,.3),'rb')],{('platform',True,.5):'ref'}, {},600,1200,1200,frontier_cls=FakeFront)
  self.assertEqual(len(x),1)
  self.assertEqual(x[0][2]['reverse_departure'],['platform',False,.5])
  self.assertEqual(n['paired'],1)
