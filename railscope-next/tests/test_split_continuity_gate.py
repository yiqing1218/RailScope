import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipelines'))
from split_continuity_gate import split_continuity

class TestSplitContinuity(unittest.TestCase):
    def test_forward_and_reverse_same_lane_continuity(self):
        self.assertEqual(split_continuity((9,1,2,3,4),(9,1,2),(2,3),2),(1,2,3))
        self.assertEqual(split_continuity((9,1,2,3,4),(2,3),(9,1,2),2),(3,2,1))
    def test_other_crossing_lane_not_admitted(self):
        self.assertIsNone(split_continuity((1,2,3),(1,2),(2,4),2))
    def test_requires_exact_consecutive_order(self):
        self.assertIsNone(split_continuity((1,0,2,3),(1,2),(2,3),2))
    def test_no_internal_crossing_or_repeat(self):
        self.assertIsNone(split_continuity((1,2,3),(1,2,9),(2,3),2))
        self.assertIsNone(split_continuity((1,2,3,2,5),(1,2),(2,3),2))
    def test_same_arm_is_not_a_through_continuation(self):
        self.assertIsNone(split_continuity((1,2,3),(1,2),(2,1),2))
if __name__=='__main__':unittest.main()
