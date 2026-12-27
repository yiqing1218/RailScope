import unittest, tempfile, pathlib, json
from wide_joint_frontier import Reach, project
class G:
 def __init__(self): self.data={"seed":("z","n",10,40),"target":("n","s",10,40),"tail":("s","d",10,40),"off":("n","x",10,40)}
 def track(self,e,d):return self.data[e] if d else None
 def arcs(self,n):
  return [(e,t[0]==n) for e,t in self.data.items() if n in t[:2]]
 def transfer(self,a,b,n):return a!=b and "off" not in (a,b)
 def metrics(self,c,t):
  return True if all(x[1] and 0<=x[2]<x[3]<=1 for x in c) else None
class TestOutward(unittest.TestCase):
 def test_two_sides_touch_the_same_cut_and_keep_original_direction(self):
  g=G();c=("target",True,.5)
  a=Reach(g,{("seed",True,.1):"left evidence"},20)
  z=Reach(g,{("tail",True,.9):"right evidence"},20,back=True)
  self.assertEqual(a.path(c)[0][-1],["target",True,0.,.5])
  self.assertEqual(z.path(c)[0][0],["target",True,.5,1.])
  self.assertIsNone(a.path(("target",False,.5)))
  self.assertIsNone(a.path(("off",True,.5)))
 def test_reverse_frontier_keeps_physical_transfer_order_on_oneway_track(self):
  class Directed(G):
   def transfer(self,a,b,n):
    return a!=b and "off" not in (a,b) and self.data[a][1]==n and self.data[b][0]==n
   def metrics(self,c,t):
    return super().metrics(c,t) and all(self.transfer(a[0],b[0],self.data[a[0]][1]) for a,b in zip(c,c[1:]))
  g=Directed()
  f=Reach(g,{("seed",True,.1):"left"},20)
  r=Reach(g,{("tail",True,.9):"right"},20,back=True)
  self.assertIn(("n","target"),r.visited)
  self.assertEqual(r.path(("seed",True,.5))[0],[["seed",True,.5,1.],["target",True,0.,1.],["tail",True,0.,.9]])
  self.assertTrue(f.path(("tail",True,.5)))
  self.assertIsNone(r.path(("target",False,.5)))
  self.assertIsNone(r.path(("off",True,.5)))
 def test_multianchor_and_limit_disclosed(self):
  g=G();a=Reach(g,{("seed",True,.1):"left evidence"},20,limit=1)
  self.assertTrue(a.limited)
 def test_both_terminal_sides_are_kept_as_independent_ports(self):
  from unittest.mock import patch
  from wide_joint_frontier import terminal_platform_cuts
  rows=[{"platform":9,"side":-1,"median_way":11},{"platform":9,"side":1,"median_way":12}]
  def q(_g,v,max_alignment_error_m=1.5): return [(str(v["median_way"]),True,.5)]
  with patch("wide_joint_frontier.project",q):
   a=terminal_platform_cuts(None,rows)
  self.assertEqual({k[0] for k in a},{"11","12"})
 def test_path_direction_is_not_flipped_on_reverse_search(self):
  g=G();rev=Reach(g,{("tail",True,.9):"right evidence"},20,back=True)
  self.assertIsNotNone(rev.path(("target",True,.5)))
  self.assertIsNone(rev.path(("target",False,.5)))
 def test_connector_order_does_not_take_relation_member_order_as_direction(self):
  from corridor_plan import linear_chain
  g=G()
  def edge(e):return (*g.data[e][:2],)
  g.edge=edge
  self.assertEqual([k[0] for k in linear_chain(g,{"tail","target"},"n")],["target","tail"])
  self.assertIsNone(linear_chain(g,{"tail","target","off","seed"},"n"))
if __name__=="__main__":unittest.main()
