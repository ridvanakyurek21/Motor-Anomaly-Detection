import copy
import unittest
from App.AI.tools.compare_shape_candidate import transform

class ShapeCandidateTests(unittest.TestCase):
    def test_common_log_amplitude_cancels_without_mutating_input(self):
        d={'windows':[{'features':[1.,2.,3.],'start_us':5}]}
        original=copy.deepcopy(d)
        a=transform(d)
        b=transform({'windows':[{'features':[6.,7.,8.],'start_us':5}]})
        self.assertEqual(a,b)
        self.assertEqual(d,original)
        self.assertEqual(a['windows'][0]['features'],[1.,2.,0.])

    def test_relative_shape_change_is_retained(self):
        a=transform({'windows':[{'features':[1.,2.,3.]}]})
        b=transform({'windows':[{'features':[1.,3.,3.]}]})
        self.assertNotEqual(a,b)

if __name__=='__main__':unittest.main()
