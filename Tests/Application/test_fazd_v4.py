import unittest,copy,importlib.util
from pathlib import Path
from App.AI.fazd_v3 import hybrid,core
from App.AI.fazd_v4.engine import Monitor,Rules
spec=importlib.util.spec_from_file_location('metrics',Path(__file__).resolve().parents[2]/'App/AI/work/v4/metrics.py')
metrics=importlib.util.module_from_spec(spec);spec.loader.exec_module(metrics)
class V4Tests(unittest.TestCase):
    def test_episode_boundary(self):
        self.assertEqual(metrics.episodes([0,500000,2000000,4000000]),2)
    def test_missed_fault_stays_in_denominator(self):
        row={'score':{'events':[{'fault':'imbalance','detected':False}],'healthy_hours':0,'fa_events':0}}
        self.assertEqual(metrics.aggregate([row])['faults']['imbalance']['n'],1)
        self.assertEqual(metrics.aggregate([row])['macro'],0)
    def test_unknown_onset_has_no_numeric_latency(self):
        d={'t_us':10,'status':'anomaly','labels':['overload'],'ai_labels':[]}
        result=metrics.score([d],[{'fault':'overload','start':0,'end':100,'onset_known':False}],0,100)
        self.assertTrue(result['events'][0]['detected']);self.assertIsNone(result['events'][0]['latency_s'])
    def test_v3_rules_are_not_mutated(self):
        r=core.RulesV2();before=copy.deepcopy(vars(r));m=Monitor(r,None,variant='B_light_load')
        self.assertEqual(vars(r),before);self.assertEqual(m.rules.overload_b_ratio,1.1)
        self.assertIs(type(r),core.RulesV2)
    def test_reserved_samples_guard(self):
        from App.AI.tools import v4_bench
        import os
        if os.environ.get('V4_FINAL_GATE'):self.skipTest('final gate opened')
        with self.assertRaises(ValueError):v4_bench.load('tg-R5-r1')
    def test_shared_reference_groups_are_closed(self):
        from App.AI.tools import v4_bench as b
        groups=b.read(b.OUT/'cv_groups.json')['groups']
        for sid in b.read(b.OUT/'split.json')['dev']:
            for ref in b.references(sid):self.assertEqual(groups[sid],groups[ref])
    def test_abstain_keeps_hardware_protections(self):
        from unittest.mock import patch
        original={'t_us':1,'status':'anomaly','labels':['supply','sensor','thermal','imbalance','vibration'],
                  'ai_labels':['ai:vibration'],'quality':[['adxl_rate','gap']], 'reasons':{}}
        mon=Monitor(core.RulesV2(),None,variant='F_abstain')
        with patch.object(hybrid.Monitor,'tick',return_value=original):d=mon.tick()
        self.assertTrue(d['abstain'])
        self.assertEqual(set(d['labels']),{'supply','sensor','thermal'})
        self.assertEqual(d['status'],'anomaly')
if __name__=='__main__':unittest.main()
