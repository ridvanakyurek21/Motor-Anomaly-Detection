import unittest
from App.AI.tools.fit_condition_v3 import transform

class ConditionFeaturesTests(unittest.TestCase):
    def test_amplitude_is_preserved_and_ratios_are_correct(self):
        original={'windows':[{'features':[2.,5.,7.]}]}
        changed=transform(original)
        self.assertEqual(changed['windows'][0]['features'],[2.,3.,5.])
        self.assertEqual(original['windows'][0]['features'],[2.,5.,7.])

    def test_common_amplitude_changes_only_first_coordinate(self):
        a=transform({'windows':[{'features':[2.,5.,7.]}]})['windows'][0]['features']
        b=transform({'windows':[{'features':[3.,6.,8.]}]})['windows'][0]['features']
        self.assertEqual(b[0]-a[0],1.)
        self.assertEqual(a[1:],b[1:])
