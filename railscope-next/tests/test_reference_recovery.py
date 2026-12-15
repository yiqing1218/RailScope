from types import SimpleNamespace
import unittest
from research_graph import RailGraph
from recover_reference_routes import solve, pick_evidence, clock


class RecoveryTest(unittest.TestCase):
    def graph(self):
        g=object.__new__(RailGraph)
        g.edges={'a':(1,2,10,'conventional',True,False),'b':(2,3,10,'conventional',True,True),
                 'c':(3,4,10,'conventional',True,False),'x':(5,6,1,'conventional',True,True)}
        g.permits_turn=lambda a,b: a[0]!=b[0] or a[1]==b[1]
        return g

    def leg(self, e, cost=1, f=True, start=0., end=1.):
        return e,[(e,f,start,end)],cost,None

    def test_alternate_anchor_beats_disconnected_cheapest(self):
        legs,course=solve(self.graph(),[[self.leg('x'),self.leg('a',5)],[self.leg('b')],[self.leg('c')]])
        self.assertEqual([l[0] for l in legs],['a','b','c'])
        self.assertEqual(len(course),3)

    def test_missing_or_reverse_does_not_bind(self):
        self.assertIsNone(solve(self.graph(),[[self.leg('a')],[],[self.leg('c')]]))
        self.assertIsNone(solve(self.graph(),[[self.leg('b')],[self.leg('b',f=False,start=1.,end=0.)]]))
        self.assertIsNone(solve(self.graph(),[[self.leg('a',end=.5)],[self.leg('b')]]))

    def test_same_edge_cut_requires_identical_anchor(self):
        self.assertIsNone(solve(self.graph(),[[self.leg('a',end=.4)],[self.leg('a',start=.41)]]))
        self.assertEqual(solve(self.graph(),[[self.leg('a',end=.4)],[self.leg('a',start=.4)]])[1],
                         [('a',True,0.,1.)])

    def test_evidence_requires_time_and_unique_adjacent_pair(self):
        a=('id1','甲',40,50);b=('id2','乙',52,53); e=(a[1:],b[1:],{'via_line':'线'})
        self.assertEqual(pick_evidence([a,b],[e]),{0:e[2]})
        self.assertEqual(pick_evidence([a,('another','乙',51,53)],[e]),{})
        self.assertEqual(pick_evidence([a,b,a,b],[e]),{})
        self.assertEqual(clock('00:00:01','1'),86401)


if __name__=='__main__':
    unittest.main()
