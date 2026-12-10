import unittest
import math
from App.AI.tools.v3_combined_training import eligible, training_run, learn, restore_run, real_summary
from App.AI.fazd_v3 import hybrid as H


class CombinedV3Test(unittest.TestCase):
    def test_only_verified_healthy_enters_normal_training(self):
        self.assertTrue(eligible(dict(status='valid',faults=[])))
        self.assertTrue(eligible(dict(status='valid_with_note',faults=[])))
        for status,faults in [('uncertain',[]),('invalid',[]),('valid',['imbalance'])]:
            self.assertFalse(eligible(dict(status=status,faults=faults)))

    def test_temporal_halves_do_not_use_future_values_for_center(self):
        r=training_run({40:[dict(cur_med=.1)]*10+[dict(cur_med=.2)]*10})
        self.assertAlmostEqual(r['center'][40]['cur_med'],H.transform('cur_med',.1))
        self.assertEqual(len(r['ticks']),10)
        self.assertTrue(all(abs(x['cur_med']-H.transform('cur_med',.2))<1e-9 for _,x in r['ticks']))

    def test_removed_ticks_do_not_create_fake_persistence(self):
        rows=[dict(cur_med=.1,_t_us=i*500000) for i in range(20)]
        rows[15]['_t_us']=20e6
        r=training_run({40:rows})
        self.assertIn((-1,{}),r['ticks'])

    def records(self):
        run=training_run({40:[dict(cur_med=.1)]*20})
        return [dict(session=s,day=d,source=src,training_ticks=10,run=run)
                for s,d,src in [('old','13','faz-c-v1'),('test','27','taguchi-l9'),('tag','26','taguchi-l9')]]

    def test_day_exclusion_includes_all_test_day_training_records(self):
        p=learn(self.records(),excluded_day='27')
        self.assertEqual(set(p['training_sessions']),{'old','tag'})
        self.assertNotIn('27',p['training_days'])

    def test_old_only_control_and_pair_exclusion(self):
        self.assertEqual(learn(self.records(),old_only=True)['training_sessions'],['old'])
        self.assertEqual(learn(self.records(),excluded_sessions=('old','test'))['training_sessions'],['tag'])
        with self.assertRaises(ValueError):learn(self.records(),old_only=True,excluded_sessions=('old',))

    def test_serialized_duty_keys_restored(self):
        r=restore_run(dict(center={'40':{'cur_med':0}},s_comm={'40':{'cur_med':0}},ticks=[['40',{'cur_med':0}]]))
        self.assertIn(40,r['center']);self.assertEqual(r['ticks'][0][0],40)

    def test_reloading_same_calibration_uses_new_prior_scale(self):
        old=H.NormalModel(dict(features={'cur_med':.1},tau={'cur_med':4})).fit({40:[dict(cur_med=.1)]*10})
        new=H.NormalModel(dict(features={'cur_med':.2},tau={'cur_med':4})).load(old.state())
        self.assertEqual(old.center,new.center)
        self.assertGreater(new.scale[40]['cur_med'],old.scale[40]['cur_med'])

    def test_learned_rules_exclude_test_day_and_restore_parameters(self):
        from App.AI.tools.v3_full_retraining import fit_rules, rule_object
        from App.AI.fazd_v3 import core
        def row(ratio):
            r={k:None for k in core.RES_KEYS}
            r.update(current_mean=math.log(ratio),current_amp_1x=None,_tone=None)
            return r
        records=[dict(session='train',day='26',residuals=[row(1.0)]),
                 dict(session='test',day='27',residuals=[row(100.0)])]
        fit=fit_rules(records,excluded_day='27')
        self.assertEqual(fit['sessions'],['train'])
        self.assertEqual(rule_object(fit).overload_b_ratio,1.30)
        self.assertTrue(rule_object(fit).use_order)

    def test_integrity_verifier_accepts_string_paths_and_rejects_mutation(self):
        from App.AI.tools.v3_full_retraining import verify_protected
        from App.AI.tools.event_shadow import sha
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'source.txt';path.write_text('original')
            expected={str(path):sha(path)}
            verify_protected(expected)
            path.write_text('modified')
            with self.assertRaises(AssertionError):verify_protected(expected)

    def test_latency_counts_only_actual_load_interval(self):
        def dec(t):return dict(t_us=t,duty=40,status='anomaly',labels=['overload'],ai_labels=[],quality=[],ai=None)
        meta=dict(session_id='x',day='d',source='taguchi-l9',faults=['overload'],
                  metrics=[dict(start_us=0,end_us=60e6,duty_percent=40,load_window_s=[10,20])])
        r,_=real_summary(meta,[dec(2e6),dec(15e6)],[(40,0,60e6)])
        self.assertEqual(r['phase_targets'][0]['latency_s'],5)
        r,_=real_summary(meta,[dec(2e6)],[(40,0,60e6)])
        self.assertIsNone(r['phase_targets'][0]['latency_s'])
