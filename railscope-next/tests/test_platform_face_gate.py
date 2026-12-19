"""Regression: stop_position alone does not make a track boardable."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipelines'))
from platform_face_gate import inspect_platform_contact
from shapely.geometry import LineString,Point,Polygon

class FaceTests(unittest.TestCase):
    def setUp(self):
        self.train=Point(0,0)
        self.candidate={'A':Polygon([(2,-5),(4,-5),(4,5),(2,5)])}
    def test_adjacent_without_other_rail_is_geometric_contact(self):
        q=inspect_platform_contact(self.train,self.candidate,{'train':LineString([(0,-3),(0,3)])},{'train'})
        self.assertTrue(q[0]['adjacent'])
        self.assertEqual(q[0]['reason'],'mapped_edge_clear')
    def test_intervening_track_overrides_near_platform(self):
        rails={'other':LineString([(1,-2),(1,2)])}
        q=inspect_platform_contact(self.train,self.candidate,rails,set())
        self.assertEqual(q[0]['blockers'],['other'])
        self.assertFalse(q[0]['adjacent'])
    def test_distinct_platform_and_track_layers_do_not_grant_or_deny(self):
        q=inspect_platform_contact(self.train,self.candidate,{},set())
        self.assertFalse(q[0]['adjacent'])
        self.assertEqual(q[0]['reason'],'rail_inventory_not_confirmed')
    def test_far_mapped_edge_stays_unproven(self):
        p={'B':Polygon([(5,-3),(6,-3),(6,3),(5,3)])}
        q=inspect_platform_contact(self.train,p,{'train':LineString([(0,-3),(0,3)])},{'train'})
        self.assertEqual(q[0]['reason'],'edge_outside_contact_band')
if __name__=='__main__':unittest.main()
