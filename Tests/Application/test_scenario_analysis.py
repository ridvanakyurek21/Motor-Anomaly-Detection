import unittest
from App.AI.tools.scenario_analysis import paired_latency,gate


class ScenarioAnalysisTest(unittest.TestCase):
    def test_net_gain_does_not_hide_lost_true_fault(self):
        rows=[dict(id='x',variants={'baseline':dict(hits=['overload'],latency_s={'overload':1}),
                                  'candidate':dict(hits=['imbalance'],latency_s={'imbalance':1})})]
        p=paired_latency(rows,'candidate')
        self.assertEqual(p['lost_targets'],[dict(case='x',target='overload')])
        base=dict(errors=0,hits=10,wrong_names=5,healthy_alarm=5,critical_misses=0,quality_hits=10)
        candidate=dict(base,hits=12,wrong_names=3)
        result=gate(candidate,base,p)
        self.assertFalse(result['accepted']);self.assertFalse(result['checks']['no_target_loss'])

    def test_gate_rejects_false_alarm_trade_and_latency_regression(self):
        base=dict(errors=0,hits=10,wrong_names=5,healthy_alarm=5,critical_misses=0,quality_hits=10)
        p=dict(lost_targets=[],p95_delta_s=0)
        good=dict(base,wrong_names=3)
        self.assertTrue(gate(good,base,p)['accepted'])
        self.assertFalse(gate(dict(good,healthy_alarm=6),base,p)['accepted'])
        self.assertFalse(gate(good,base,dict(p,p95_delta_s=2.1))['accepted'])
        self.assertFalse(gate(dict(good,errors=1),base,p)['accepted'])


    def test_ai_symptom_is_not_promoted_to_wrong_physical_cause(self):
        from App.AI.tools.scenario_oracle_audit import diagnostic_view
        view=diagnostic_view(dict(labels=['imbalance'],ai_labels=['ai:current_ripple']))
        self.assertEqual(view['physical_diagnoses'],['imbalance'])
        self.assertEqual(view['ai_symptoms'],['current_ripple'])
        self.assertNotIn('overload',view['physical_diagnoses'])
