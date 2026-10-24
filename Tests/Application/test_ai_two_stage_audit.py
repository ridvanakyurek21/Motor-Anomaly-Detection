import json,unittest
from pathlib import Path
import numpy as np
from App.AI.tools.two_stage_audit import choose,known_fault_index

class TestReviewCalibration(unittest.TestCase):
    def test_recall_constraint_and_specificity(self):
        values=[.1,.4,.5,.6,.9];labels=[0,0,1,1,1]
        t=choose(values,labels);self.assertEqual(t,.5)
        self.assertTrue(all(s>=t for s,y in zip(values,labels)if y))
    def test_one_fault_cannot_be_sacrificed_in_small_cohort(self):
        self.assertEqual(choose([.8,.2,.7,.9],[0,1,1,1]),.2)
    def test_invalid_calibration(self):
        for s,y in [([.1],[0]),([float('nan'),.2],[0,1]),([.1],[0,1])]:
            with self.assertRaises(ValueError):choose(s,y)
    def test_display_index_order_and_boundary(self):
        for t in (.1,.5,.9):
            s=[known_fault_index(v,t)for v in np.linspace(0,1,101)]
            self.assertEqual(s[0],0);self.assertEqual(s[-1],100);self.assertEqual(known_fault_index(t,t),50)
            self.assertTrue(np.all(np.diff(s)>0))
    def test_invalid_index_inputs(self):
        for v,t in [(-1,.5),(1.1,.5),(.5,0),(.5,1),(float('nan'),.5)]:
            with self.assertRaises(ValueError):known_fault_index(v,t)
    def test_outer_groups_not_used_for_calibration(self):
        p=Path('App/AI/work/two-stage-audit-v1/results.json')
        if not p.exists():self.skipTest('Run correction study first')
        r=json.loads(p.read_text());self.assertEqual(len(r['records']),37)
        for a in r['audit']:self.assertFalse(set(a['held_ids'])&set(a['calibration_ids']))
        for m in r['metrics'].values():self.assertEqual(m['TP']+m['FN'],27);self.assertEqual(m['TN']+m['FP'],10)
