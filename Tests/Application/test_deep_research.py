import copy
import unittest
from App.AI.tools import deep_engine as E,deep_frames as D,deep_current as C

class CurrentTrendTests(unittest.TestCase):
    def setUp(self):
        self.model=E.H.NormalModel(D.S.read(D.E.PRIOR)).load(D.S.read(D.R.OUT/'states.json')['states']['2026-11-26']['model'])
        self.cur=E.H.untransform('cur_med',self.model.center[60]['cur_med'])
    def step(self,det,ratio=1.09,t=1_000_000,phase=(60,0,100_000_000),quality=(),sensor=False):
        return det.step(t,phase,dict(cur_med=self.cur*ratio),self.model,60,quality,sensor)
    def test_normal_signal_never_accumulates(self):
        d=E.CurrentTrend()
        for i in range(100):self.assertFalse(self.step(d,1.02,(i+1)*500_000)['active'])
    def test_small_sustained_change_eventually_signals(self):
        d=E.CurrentTrend();result=None
        for i in range(30):result=self.step(d,1.09,(i+1)*500_000)
        self.assertTrue(result['active']);self.assertFalse(result['physical_root_cause_confirmed'])
    def test_single_spike_not_confirmed(self):
        d=E.CurrentTrend();self.assertFalse(self.step(d)['active']);self.assertFalse(self.step(d,1.,1_500_000)['active'])
    def test_phase_change_resets(self):
        d=E.CurrentTrend()
        for i in range(15):self.step(d,t=(i+1)*500_000)
        r=self.step(d,t=8_000_000,phase=(60,7_500_000,100_000_000));self.assertLess(r['cumulative'],1)
    def test_quality_and_sensor_errors_reset(self):
        for args in [dict(quality=[['adxl_rate','bad']]),dict(sensor=True)]:
            d=E.CurrentTrend()
            for i in range(15):self.step(d,t=(i+1)*500_000)
            self.assertEqual(self.step(d,t=8_000_000,**args)['cumulative'],0)
    def test_outside_small_change_gap_resets(self):
        d=E.CurrentTrend()
        for i in range(15):self.step(d,t=(i+1)*500_000)
        self.assertEqual(self.step(d,1.30,8_000_000)['cumulative'],0)
    def test_time_gap_resets(self):
        d=E.CurrentTrend()
        for i in range(15):self.step(d,t=(i+1)*500_000)
        self.assertLess(self.step(d,t=20_000_000)['cumulative'],1)
    def test_independent_oracle_matches_chosen_offline_candidate(self):
        cache=D.readz(D.OUT/'real_frames/tg-R5-a5.json.gz');m=E.H.NormalModel(D.S.read(D.E.PRIOR)).load(cache['state']['model']);det=E.CurrentTrend();got=[]
        for f in cache['frames']:
            d=f['decision'];r=det.step(d['t_us'],f['phase'],f['x'],m,d['duty'],d['quality'],'sensor' in d['diagnoses'])
            if r['active']:got.append(d['t_us'])
        dec=C.replay(cache,dict(model='none',floor=.08,h=1,k=.1));expected=[d['t_us'] for d in dec if 'ai:current_trend' in d['ai_labels']]
        self.assertEqual(got,expected);self.assertTrue(got)
    def test_duplicate_timestamp_cannot_accumulate_fake_persistence(self):
        d=E.CurrentTrend();first=self.step(d,t=1_000_000)
        for _ in range(100):r=self.step(d,t=1_000_000)
        self.assertEqual(r['cumulative'],first['cumulative']);self.assertFalse(r['active'])
    def test_backwards_clock_restarts_accumulation(self):
        d=E.CurrentTrend()
        for i in range(20):self.step(d,t=(i+1)*500_000)
        self.assertLess(self.step(d,t=500_000)['cumulative'],1)
    def test_unrelated_alarm_does_not_unlock_load_prediction(self):
        from App.AI.tools.deep_fusion import current_alarm_gate
        self.assertFalse(current_alarm_gate(dict(labels=['thermal'],ai_labels=['ai:thermal'])))
        self.assertTrue(current_alarm_gate(dict(labels=[],ai_labels=['ai:current_trend'])))
    def test_current_category_cannot_borrow_thermal_persistence(self):
        from App.AI.tools.deep_fusion import CausalCurrentGate
        g=CausalCurrentGate()
        for i in range(5):
            labels=['ai:thermal']+(['ai:current_ripple'] if i==3 else [])
            d=dict(t_us=(i+1)*500_000,labels=[],ai_labels=labels)
            self.assertFalse(g.step(d,(60,0)))
    def test_new_gate_is_a_subset_of_old_instant_gate(self):
        import random
        from App.AI.tools.deep_fusion import CausalCurrentGate,current_alarm_gate
        rng=random.Random(426271);g=CausalCurrentGate()
        for i in range(1000):
            d=dict(t_us=(i+1)*500_000,labels=['overload'] if rng.random()<.1 else [],ai_labels=[])
            if rng.random()<.6:d['ai_labels'].append('ai:current_ripple')
            if rng.random()<.05:d['ai_labels'].append('ai:current_trend')
            if g.step(d,(60,(i//100)*50_000_000)):self.assertTrue(current_alarm_gate(d))
    def test_integer_and_json_string_centres_produce_same_vector(self):
        import numpy as np
        from App.AI.tools.deep_supervised import features
        c=D.readz(D.OUT/'real_frames/tg-R5-a5.json.gz');f=c['frames'][20];other=copy.deepcopy(c)
        other['state']['model']['center']={int(k):v for k,v in c['state']['model']['center'].items()}
        np.testing.assert_equal(np.array(features(c,f,'full'),dtype=float),np.array(features(other,f,'full'),dtype=float))
    def test_prefix_invariance(self):
        c=D.readz(D.OUT/'real_frames/tg-R5-a5.json.gz');cfg=dict(model='none',floor=.08,h=1,k=.1)
        full=C.replay(c,cfg);short=copy.deepcopy(c);short['frames']=short['frames'][:30]
        self.assertEqual(C.replay(short,cfg),full[:30])

if __name__=='__main__':unittest.main()
