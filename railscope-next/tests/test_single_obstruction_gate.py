import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pipelines'))
from single_obstruction_gate import analyze

class TestGate(unittest.TestCase):
    def test_all_alternatives_returned_even_if_shortest_route_isnt_unique(self):
        graph = {'A':('b','c','p'), 'b':('Z',), 'c':('d',), 'd':('Z',), 'p':('r',), 'r':('Z',), 'Z':()}
        x=analyze(graph,'A','Z',{'b','d','p','r'})
        self.assertFalse(x.baseline)
        self.assertEqual(dict(x.witnesses),{'b': ('A','b','Z'), 'd': ('A','c','d','Z')})
    def test_two_gates_and_reverse_not_inferred(self):
        graph = {1:(2,), 2:(3,), 3:(4,), 4:()}
        self.assertEqual(analyze(graph,1,4,{2,3}).witnesses, ())
        self.assertEqual(analyze(graph,4,1,{2}).witnesses, ())
    def test_blocked_endpoint_is_never_silently_admitted(self):
        graph={'A':('B',),'B':()}
        self.assertEqual(analyze(graph,'A','B',{'A'}).witnesses, ())
        self.assertFalse(analyze(graph,'A','B',{'B'}).baseline)
        self.assertTrue(analyze(graph,'A','B',set()).baseline)
    def test_directional_states_share_only_same_scoped_label(self):
        graph={'start':('e+','e-'),'e+':('v+',),'e-':('dead',),
               'v+':('end',),'end':(), 'dead':()}
        x=analyze(graph,'start','end',{'e+','e-'})
        self.assertEqual(dict(x.witnesses),{'e+': ('start','e+','v+','end')})
    def test_dangling_destination_preserved(self):
        x=analyze({'A':('block',),'block':('Z',)},'A','Z',{'block'})
        self.assertEqual(x.witnesses,(('block',('A','block','Z')),))
if __name__=='__main__':
    unittest.main()
