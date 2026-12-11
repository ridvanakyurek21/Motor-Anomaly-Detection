"""Isolated research contract tests; no hardware or Ollama."""
import copy
import unittest
from App.AI.tools import combination_engine as C, combination_experiment as X


class CombinationResearchTests(unittest.TestCase):
    def decision(self,labels=(),ai=()):
        return dict(t_us=1_000_000,duty=60,labels=list(labels),ai_labels=list(ai),status='anomaly' if labels or ai else 'normal',
                    snapshot={},quality=[],ai=None,reasons={})
    def monitor(self,v):
        m=object.__new__(C.CombinationMonitor);m.a,m.b,m.c=C.switches(v)
        m._phase_key=None;m._mixed_count=0;m._mixed_last=None;m._mixed_until=0;m._mixed_cal={'60':dict(valid=True,ratio=3)};m.win_active=None
        return m
    def test_factorial_unique(self):
        self.assertEqual(len(set(C.VARIANTS)),12)
        self.assertEqual({C.switches(v) for v in C.VARIANTS},{(a,b,c) for a in [0,1] for b in [0,1] for c in [0,1,2]})
    def test_ripple_is_not_overload(self):
        d=self.monitor(C.BASELINE).decorate(self.decision(ai=['ai:current_ripple']),[],None,(60,0,10_000_000))
        self.assertEqual(X.confirmed(d),set());self.assertTrue(d['early_alert'])
    def test_unsupported_name_preserves_warning(self):
        d=self.monitor('A0B1C0').decorate(self.decision(['imbalance']),[],None,(60,0,10_000_000))
        self.assertEqual(d['diagnoses'],[]);self.assertEqual(d['provisional'],['periodic_current']);self.assertTrue(d['early_alert'])
    def test_supported_name_retained(self):
        r={'extra':{'order1x_p':1e-5}}
        d=self.monitor('A0B1C0').decorate(self.decision(['imbalance']),[],r,(60,0,10_000_000))
        self.assertEqual(d['diagnoses'],['imbalance']);self.assertTrue(d['order_supported'])
    def test_nan_p_is_not_evidence(self):
        self.assertFalse(C.strong_order({'extra':{'order1x_p':float('nan')}}))
    def test_mixed_needs_two_windows(self):
        m=self.monitor('A0B0C2');phase=(60,0,10_000_000)
        r=dict(pwm_percent=60,start_us=0,end_us=1_000_000,fired=['overload_b'],extra={'order1x_p':1e-5},residual={})
        d=m.decorate(self.decision(['overload']),[r],r,phase);self.assertNotIn('imbalance',d['diagnoses'])
        r=copy.deepcopy(r);r['end_us']=3_000_000
        d=m.decorate(self.decision(['overload']),[r],r,phase);self.assertIn('imbalance',d['diagnoses'])
    def test_conservative_does_not_invent_missing_adxl(self):
        m=self.monitor('A0B0C1');phase=(60,0,10_000_000)
        for t in [1_000_000,3_000_000]:
            r=dict(pwm_percent=60,start_us=0,end_us=t,fired=['overload_b'],extra={'order1x_p':1e-5},residual={})
            d=m.decorate(self.decision(['overload']),[r],r,phase)
        self.assertNotIn('imbalance',d['diagnoses'])
    def test_conservative_accepts_corroborated_persistence(self):
        m=self.monitor('A0B0C1');phase=(60,0,10_000_000)
        import math
        for t in [1_000_000,3_000_000]:
            r=dict(pwm_percent=60,start_us=0,end_us=t,fired=['overload_b'],extra={'order1x_p':1e-5},residual={'vib_amp_1x':math.log(4)})
            d=m.decorate(self.decision(['overload']),[r],r,phase)
        self.assertIn('imbalance',d['diagnoses'])
    def test_phase_transition_drops_mixed_state(self):
        m=self.monitor('A0B0C2');phase=(60,0,10_000_000)
        for t in [1_000_000,3_000_000]:
            r=dict(pwm_percent=60,start_us=0,end_us=t,fired=['overload_b'],extra={'order1x_p':1e-5},residual={})
            m.decorate(self.decision(['overload']),[r],r,phase)
        d=m.decorate(self.decision(['overload']),[],None,(80,500_000,10_000_000))
        self.assertNotIn('imbalance',d['diagnoses'])
    def test_root_cause_scoring_does_not_reward_current_ripple(self):
        d=self.monitor(C.BASELINE).decorate(self.decision(ai=['ai:current_ripple']),[],None,(60,0,10_000_000))
        spec=dict(required=['overload'],allowed=['overload'],quality_required=False)
        score=X.score([d],[(60,0,10_000_000)],spec,0,5_000_000)
        self.assertEqual(score['hits'],[]);self.assertTrue(score['early_detected'])
    def test_manifest_seeds_disjoint(self):
        a=X.manifest('dev',16);b=X.manifest('sealed',8)
        self.assertEqual(len(a),320);self.assertEqual(len(b),160)
        self.assertFalse({c['seed'] for c in a}&{c['seed'] for c in b})
    def test_context_leaves_other_features_unchanged(self):
        art=C.S.read(C.OUT/'context_prior.json');state=C.S.read(C.R.OUT/'states.json')['states']['2026-11-26']['model']
        old=C.H.NormalModel(art['base']).load(state);new=C.ContextNormalModel(art).load(state)
        for d in old.scale:
            for f in old.scale[d]:
                if f not in C.RMS:self.assertEqual(old.scale[d][f],new.scale[d][f])
        self.assertEqual(set(old.center),set(new.tau_by_duty))

if __name__=='__main__':unittest.main()
