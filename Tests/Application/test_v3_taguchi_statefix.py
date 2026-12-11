import unittest
from unittest.mock import patch
from App.AI.tools import v3_taguchi_statefix as T

class TrainingPolicyTests(unittest.TestCase):
    def meta(self,**kw):
        r=dict(status='valid',faults=[],source='taguchi-l9',setup={});r.update(kw);return r
    def record(self,sid,source,days):
        return dict(session=sid,source=source,day=days[0],days=days,members=[sid],training_ticks=60,
            run=dict(center={40:{'ntc':25}},s_comm={40:{'ntc':.1}},ticks=[(40,{'ntc':25.1})]*60))
    def test_faults_never_normal_training(self):
        self.assertFalse(T.eligible(self.meta(faults=['imbalance'])))
        self.assertFalse(T.eligible(self.meta(status='uncertain')))
        self.assertTrue(T.eligible(self.meta(status='valid_with_note')))
    def test_taguchi_encoder_mask(self):
        self.assertTrue(T.mask(self.meta()))
    def test_day_excludes_both_ends_of_pair(self):
        rows=[self.record('a','faz-c-v1',['day1','day2']),self.record('b','taguchi-l9',['day3'])]
        p=T.fit(rows,'combined_pairs',excluded_day='day2')
        self.assertEqual(p['training_members'],[['b']]);self.assertNotIn('day2',p['training_days'])
    def test_old_control_excludes_taguchi(self):
        rows=[self.record('a','faz-c-v1',['day1']),self.record('b','taguchi-l9',['day3'])]
        p=T.fit(rows,'old_halves');self.assertEqual(p['training_members'],[['a']])
    def test_final_combined_includes_both_sources(self):
        rows=[self.record('a','faz-c-v1',['day1']),self.record('b','taguchi-l9',['day3'])]
        p=T.fit(rows,'combined_halves');self.assertEqual(p['training_members'],[['a'],['b']]);self.assertFalse(p['synthetic_training'])
    def test_endpoint_exclusion(self):
        a=self.record('a','faz-c-v1',['day1']);a['members']=['ref','a']
        p=T.fit([a,self.record('b','taguchi-l9',['day3'])],'combined_pairs',excluded_sessions=['ref'])
        self.assertEqual(p['training_members'],[['b']])

class GuardedPriorTests(unittest.TestCase):
    def test_scores_cannot_exceed_historical_prior(self):
        import random
        from App.AI.tools import v3_taguchi_guarded as G
        old=T.S.read(T.E.PRIOR);raw=T.S.read(T.OUT/'final_priors.json')
        state=T.S.read(T.R.OUT/'states.json')['states']['2026-11-26']['model']
        rng=random.Random(20261211)
        for variant in ['combined_halves','combined_pairs']:
            guarded=G.widen(old,raw[variant]);a=T.H.NormalModel(old).load(state);b=T.H.NormalModel(guarded).load(state)
            for duty,centre in a.center.items():
                for _ in range(100):
                    x={f:T.H.untransform(f,v+rng.gauss(0,1)) for f,v in centre.items()}
                    za=a.z(x,duty);zb=b.z(x,duty)
                    self.assertLessEqual(b.pct(zb),a.pct(za)+1e-9)
                    for f in za:self.assertLessEqual(b.ratio(f,zb[f]),a.ratio(f,za[f])+1e-9)
    def test_guard_retains_taguchi_training_provenance(self):
        from App.AI.tools import v3_taguchi_guarded as G
        old=T.S.read(T.E.PRIOR);new=T.S.read(T.OUT/'final_priors.json')['combined_pairs'];p=G.widen(old,new)
        self.assertEqual(p['training_members'],new['training_members'])
        self.assertFalse(p['synthetic_training'])

if __name__=='__main__':unittest.main()
