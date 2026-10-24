import copy,json,unittest
from pathlib import Path
import numpy as np
from App.AI import monitor_model as mm
from App.AI.tools.personal_monitor_study import data

class TestPersonalMonitor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rows,cls.anchors,_=data()
    def test_reference_records_excluded_from_targets(self):
        ids={r['record_id']for r in self.anchors.values()}
        self.assertEqual(len(ids),9);self.assertEqual(len(self.rows),136)
        self.assertFalse(ids&{r['record_id']for r in self.rows})
    def test_reference_matches_speed_and_group(self):
        for r in self.rows:
            self.assertEqual(r['rpm'],r['reference']['rpm']);self.assertEqual(r['group'],r['reference']['group']);self.assertEqual(r['reference']['label'],0)
    def test_missing_reference_rejected(self):
        r=copy.deepcopy(self.rows[0]);del r['reference']
        with self.assertRaises(ValueError):mm.vector(r,'personal_energy')
    def test_faulty_reference_rejected(self):
        r=copy.deepcopy(self.rows[0]);r['reference']['label']=1
        with self.assertRaises(ValueError):mm.vector(r,'personal_energy')
    def test_wrong_reference_condition_rejected(self):
        for key,value in [('rpm',3000),('load',64),('group',99)]:
            r=copy.deepcopy(self.rows[0]);r['reference'][key]=value
            with self.assertRaises(ValueError):mm.vector(r,'personal_energy')
    def test_self_reference_rejected(self):
        r=copy.deepcopy(self.rows[0]);r['reference']['record_id']=r['record_id']
        with self.assertRaises(ValueError):mm.vector(r,'personal_energy')
    def test_reference_changes_features_not_metadata(self):
        r=copy.deepcopy(self.rows[0]);a=mm.vector(r,'personal_energy');x=np.asarray(r['reference']['low']);x[:,:3]+=.1;r['reference']['low']=x.tolist();b=mm.vector(r,'personal_energy')
        self.assertFalse(np.array_equal(a,b));np.testing.assert_array_equal(a[-2:],b[-2:])
    def test_target_label_does_not_change_personal_features(self):
        r=copy.deepcopy(self.rows[0]);a=mm.vector(r,'personal_energy');r['label']=1-r['label'];np.testing.assert_array_equal(a,mm.vector(r,'personal_energy'))
    def test_exported_model_requires_reference(self):
        m=mm.load('App/AI/work/personal-monitor-v1/model.json');r=copy.deepcopy(self.rows[0]);del r['reference']
        with self.assertRaises(ValueError):mm.predict(m,r)
    def test_real_evaluation_groups_disjoint_and_counts(self):
        results=json.loads(Path('App/AI/work/personal-monitor-v1/candidate_results.json').read_text())
        anchor_ids={r['record_id']for r in self.anchors.values()}
        for result in results.values():
            m=result['metrics'];self.assertEqual(m['TP']+m['FN'],108);self.assertEqual(m['TN']+m['FP'],28)
            for a in result['audit']:
                self.assertFalse(set(a['held_ids'])&set(a['train_ids']));self.assertFalse(set(a['held_ids'])&set(a['calibration_ids']));self.assertFalse(anchor_ids&set(a['train_ids']));self.assertTrue(set(a['onboarding_ids'])<=anchor_ids)
