import json
import tempfile
import unittest
from pathlib import Path
from App.AI.experiment_v1 import evaluate,project_front,save_fixed
from App.AI.model import FEATURE_SCHEMA
from App.AI.schema_v2 import SampleV2


class ExperimentTests(unittest.TestCase):
    def test_front_projection_does_not_reject_rear_only_issue(self):
        s=SampleV2(0,0,1,(0,)*6,(0.,)*6,((),(),(),(),('rail',),()))
        q=dict(samples=0,first_us=None,last_us=None,front_invalid_samples=0,time_issue_samples=0)
        p=list(project_front([s],q))[0]
        self.assertEqual(p.flags,0);self.assertEqual(len(p.values),3)

    def test_gap_resets_active_alarm_and_first_alert_is_relative(self):
        model=dict(center=[0.]*3,scale=[1.]*3,threshold=3.,feature_schema=FEATURE_SCHEMA)
        def window(start):return dict(start_us=start,end_us=start+3990000,features=[4.]*3,
                                      feature_schema=FEATURE_SCHEMA,exposure_s=4)
        ws=[window(10000000),window(14000000),window(30000000),window(34000000)]
        r=evaluate(model,'r','anomalous',ws,{'first_us':10000000})
        self.assertEqual(r['alarm_events'],2)
        self.assertAlmostEqual(r['first_alert_since_record_start_s'],7.99)
        self.assertIsNone(r['fault_onset_delay_s'])

    def test_threshold_equality_is_not_positive(self):
        model=dict(center=[0.]*3,scale=[1.]*3,threshold=3.,feature_schema=FEATURE_SCHEMA)
        ws=[dict(start_us=i*4000000,end_us=i*4000000+3990000,features=[3.]*3,
                 feature_schema=FEATURE_SCHEMA) for i in range(2)]
        self.assertEqual(evaluate(model,'r','healthy',ws,{'first_us':0})['alarm_events'],0)

    def test_artifact_rewrite_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'model.json';save_fixed(p,{'x':1});save_fixed(p,{'x':1})
            with self.assertRaises(ValueError):save_fixed(p,{'x':2})
            self.assertEqual(json.loads(p.read_text()),{'x':1})

if __name__=='__main__':unittest.main()
