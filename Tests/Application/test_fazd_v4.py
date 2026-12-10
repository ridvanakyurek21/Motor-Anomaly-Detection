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
    def test_temperature_correction_keeps_raw_input_and_display(self):
        from unittest.mock import patch
        mon=Monitor(core.RulesV2(),None,variant='A_temperature')
        mon.monitoring=True;mon.pipe.fast_base={'ntc':20.};mon.pipe.ntc.append((0,30.,1000))
        sample={'sensor':2,'timestamp_us':0,'status':0,'values':{'current_a':.1}}
        with patch.object(hybrid.Monitor,'push',return_value=[]) as push:
            mon.push(sample)
            self.assertAlmostEqual(push.call_args.args[0]['values']['current_a'],.105)
        self.assertEqual(sample['values']['current_a'],.1)
        d={'t_us':0,'status':'normal','labels':[],'ai_labels':[],'quality':[], 'reasons':{},'snapshot':{'cur_ma':105.}}
        with patch.object(hybrid.Monitor,'tick',return_value=d):out=mon.tick()
        self.assertEqual(out['snapshot']['cur_ma'],100.)
        self.assertEqual(out['snapshot']['normalized_cur_ma'],105.)
    def test_mean_only_keeps_frozen_feature_unchanged(self):
        from App.AI.fazd_v4.engine import MeanNormalModel
        prior={'features':{},'tau':{f:4. for f in hybrid.AI_SPEC}}
        raw=hybrid.NormalModel(prior);fixed=MeanNormalModel(prior)
        for m in (raw,fixed):
            m.center={60:{'cur_med':hybrid.transform('cur_med',.1),'cur_std':hybrid.transform('cur_std',.0004)}}
            m.scale={60:{'cur_med':.1,'cur_std':.1}}
        fixed.ntc_ref=20.
        x={'cur_med':.1,'cur_std':0.,'ntc':30.}
        self.assertEqual(raw.z(x,60)['cur_std'],fixed.z(x,60)['cur_std'])
        self.assertGreater(fixed.z(x,60)['cur_med'],raw.z(x,60)['cur_med'])
        self.assertEqual(x['cur_med'],.1)
        explanation=fixed.explain(fixed.z(x,60),x,60)
        self.assertTrue(all(isinstance(item,dict) and 'text' in item for item in explanation))
    def test_warm_context_preserves_other_labels_and_hard_thermal(self):
        from unittest.mock import patch
        mon=Monitor(core.RulesV2(),None,variant='E_warm')
        mon.pipe.fast_base={'ntc':30.}
        for i in range(30):mon.pipe.ntc.append((i*500000,32.,1000))
        base={'t_us':14500000,'status':'anomaly','labels':[], 'ai_labels':['ai:thermal','ai:humidity'],
              'ai':{'categories':['thermal','humidity'],'active':True},'quality':[],'reasons':{},'snapshot':{'ntc':32.}}
        with patch.object(hybrid.Monitor,'tick',return_value=copy.deepcopy(base)):d=mon.tick()
        self.assertEqual(d['ai_labels'],['ai:humidity']);self.assertEqual(d['status'],'anomaly')
        base['labels']=['thermal']
        with patch.object(hybrid.Monitor,'tick',return_value=copy.deepcopy(base)):d=mon.tick()
        self.assertIn('ai:thermal',d['ai_labels']);self.assertIn('thermal',d['labels'])
    def test_fast_heating_is_not_excused(self):
        from unittest.mock import patch
        mon=Monitor(core.RulesV2(),None,variant='E_warm');mon.pipe.fast_base={'ntc':30.}
        for i in range(30):mon.pipe.ntc.append((i*500000,30.+i*.04,1000))
        base={'t_us':14500000,'status':'anomaly','labels':[], 'ai_labels':['ai:thermal'],
              'ai':{'categories':['thermal'],'active':True},'quality':[],'reasons':{},'snapshot':{'ntc':31.16}}
        with patch.object(hybrid.Monitor,'tick',return_value=base):d=mon.tick()
        self.assertIn('ai:thermal',d['ai_labels'])
if __name__=='__main__':unittest.main()
