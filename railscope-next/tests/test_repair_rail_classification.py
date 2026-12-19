import unittest
from repair_rail_classification import classify
class RailClassificationTest(unittest.TestCase):
    def test_documented_operating_main_and_branch(self):
        self.assertEqual(classify({'railway':'rail','usage':'main'}),'conventional')
        self.assertEqual(classify({'railway':'rail','usage':'branch'}),'conventional')
        self.assertEqual(classify({'railway':'rail','usage':'main','highspeed':'yes'}),'high_speed')
    def test_missing_classification_or_blocked_state_never_promoted(self):
        for tags in ({'railway':'rail'},{'railway':'narrow_gauge','usage':'main'},
                     {'railway':'rail','usage':'main','service':'siding'},
                     {'railway':'rail','usage':'main','freight':'only'},
                     {'railway':'rail','usage':'main','passenger':'no'},
                     {'railway':'rail','usage':'main','construction:railway':'rail'},
                     {'railway':'rail','usage':'main','construction':'rail'},
                     {'railway':'rail','usage':'main','disused:railway':'rail'}):
            self.assertIsNone(classify(tags),tags)
