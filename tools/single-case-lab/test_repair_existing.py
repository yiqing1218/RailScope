import unittest
from repair_existing import targets, improvement
def verdict(bad=(),seams=()):
 return {"legs":[{"index":i,"strict":i not in bad} for i in range(6)],
         "joins":[{"stop_seq":i,"same_port_and_supported":i not in seams} for i in range(1,6)]}
class RepairExisting(unittest.TestCase):
 def test_hold_good_segs_except_failed_seam_neighbours(self):
  self.assertEqual(targets(verdict([1],[1,2,5]),6),[1,4,5])
  self.assertEqual(targets(verdict(),6),[])
 def test_never_trade_an_old_failure_for_new_one(self):
  self.assertFalse(improvement(verdict([1],[2]),verdict([0],[])))
  self.assertFalse(improvement(verdict([1],[2]),verdict([],[2,3])))
  self.assertTrue(improvement(verdict([1],[2]),verdict([],[2])))
